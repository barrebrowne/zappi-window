"""Zappi evening window.

Puts the zappi into Stop from 21:00 to 23:30 UK time (covering the Fox battery's evening export
to the grid), and back into Eco+ afterwards, so the zappi can't divert battery power into the car.
The battery schedule is never changed.

Usage:
  zappi_window.py tick      # run every 10 min from 20:00 to 01:00 UK time (any runner)
  zappi_window.py status    # print zappi mode, Fox window and Octopus control state; changes nothing
  zappi_window.py set eco|stop   # one-off manual switch (used for the supervised test)

tick logic (stateless, safe to run late or repeatedly):
  * 21:00 to 23:30  -> make sure zappi is Stop (but Stop is only STARTED before 22:30; after that an
                       Eco+ zappi is left alone), UNLESS Octopus has booked a smart-charge slot
                       anywhere in that window (then keep Eco+ so the slot can charge the car).
                       If Octopus can't be read, keep Eco+ (charging the car matters more).
  * 23:30 to 03:00  -> make sure zappi is Eco+ (restore)
  * any other time                                 -> do nothing (your manual changes are left alone)
  * every switch is read back; if the zappi is still wrong after ~4 minutes of retries, exit 1 so the
    runner sends an alert.

Env vars (secrets): MYENERGI_HUB, MYENERGI_KEY, MYENERGI_SERVER (default s18.myenergi.net),
  OCTOPUS_API_KEY, OCTOPUS_ACCOUNT
Zappi modes: 1 Fast, 2 Eco, 3 Eco+, 4 Stop.
"""
import datetime as dt, json, os, sys, time, urllib.request
from zoneinfo import ZoneInfo

LDN = ZoneInfo('Europe/London')
STOP, ECO_PLUS = 4, 3
STOP_FROM, STOP_UNTIL = dt.time(21, 0), dt.time(23, 30)
LAST_STOP_START = dt.time(22, 30)   # never START Stop after this (a late GitHub run could strand it)
RESTORE_UNTIL = 3     # keep enforcing Eco+ until 03:00

HUB, KEY = os.environ['MYENERGI_HUB'], os.environ['MYENERGI_KEY']
OCTO_KEY, OCTO_ACC = os.environ.get('OCTOPUS_API_KEY', ''), os.environ.get('OCTOPUS_ACCOUNT', '')
SRV = os.environ.get('MYENERGI_SERVER', 's18.myenergi.net')

_pm = urllib.request.HTTPPasswordMgrWithDefaultRealm()
_pm.add_password(None, f'https://{SRV}', HUB, KEY)
_me = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(_pm))


def zappi():
    return json.load(_me.open(f'https://{SRV}/cgi-jstatus-Z{HUB}', timeout=30))['zappi'][0]


def _try(f):
    try:
        return f()
    except Exception as e:  # network / myenergi hiccup: report and retry
        print(f'  myenergi error: {e}')
        return None


def set_mode(want, tries=8):
    """Switch and read back. Retries for ~4 minutes, tolerating myenergi errors."""
    for i in range(tries):
        z = _try(zappi)
        if z and z.get('zmo') == want:
            return True
        _try(lambda: _me.open(f'https://{SRV}/cgi-zappi-mode-Z{HUB}-{want}-0-0-0000', timeout=30).read())
        time.sleep(20 + 10 * min(i, 3))
    z = _try(zappi)
    return bool(z) and z.get('zmo') == want


def _gql(query, variables=None, token=None):
    h = {'Content-Type': 'application/json'}
    if token:
        h['Authorization'] = token
    req = urllib.request.Request('https://api.octopus.energy/v1/graphql/',
                                 json.dumps({'query': query, 'variables': variables or {}}).encode(), h)
    return json.load(urllib.request.urlopen(req, timeout=30))


def octopus_slots():
    """Octopus smart-charge slots (planned + completed) as (start, end) aware datetimes."""
    tok = _gql('mutation($k:String!){obtainKrakenToken(input:{APIKey:$k}){token}}', {'k': OCTO_KEY})
    tok = tok['data']['obtainKrakenToken']['token']
    r = _gql('query($a:String!){plannedDispatches(accountNumber:$a){start end} '
             'completedDispatches(accountNumber:$a){start end}}', {'a': OCTO_ACC}, tok)['data']
    return [(dt.datetime.fromisoformat(d['start']), dt.datetime.fromisoformat(d['end']))
            for d in (r.get('plannedDispatches') or []) + (r.get('completedDispatches') or [])]


def slot_in_window(now, slots):
    lo = now.replace(hour=STOP_FROM.hour, minute=STOP_FROM.minute, second=0, microsecond=0)
    hi = now.replace(hour=STOP_UNTIL.hour, minute=STOP_UNTIL.minute, second=0, microsecond=0)
    return [s for s in slots if s[0] < hi and s[1] > lo]


def desired(now):
    t = now.time()
    if STOP_FROM <= t < STOP_UNTIL:
        return STOP
    if t >= STOP_UNTIL or t.hour < RESTORE_UNTIL:
        return ECO_PLUS
    return None


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    now = dt.datetime.now(LDN)
    if cmd == 'status':
        z = zappi()
        print(f'{now:%H:%M} zappi mode {z.get("zmo")} car {z.get("pst")}')
        if OCTO_KEY:
            for a, b in sorted(octopus_slots()):
                print(f'  Octopus slot {a.astimezone(LDN):%a %H:%M}-{b.astimezone(LDN):%H:%M}')
        return
    if cmd == 'set':
        want = {'eco': ECO_PLUS, 'stop': STOP}[sys.argv[2]]
    else:  # tick
        want = desired(now)
        if want is None:
            print(f'{now:%H:%M} outside the window; leaving the zappi alone')
            return
        if want == STOP and now.time() >= LAST_STOP_START:
            # Too late to start Stop. Leave the zappi as it is, unless Octopus has a slot booked,
            # in which case make sure it is on Eco+.
            try:
                hits = slot_in_window(now, octopus_slots())
            except Exception as e:
                print(f'{now:%H:%M} could not read Octopus slots ({e}); keeping Eco+')
                hits = True
            if not hits:
                print(f'{now:%H:%M} after 22:30 and no Octopus slot; leaving the zappi as it is')
                return
            want = ECO_PLUS
        if want == STOP:
            try:
                hits = slot_in_window(now, octopus_slots())
            except Exception as e:  # fail safe: never risk blocking the car's charge
                print(f'{now:%H:%M} could not read Octopus slots ({e}); keeping Eco+')
                hits, want = None, ECO_PLUS
            if hits:
                print(f'{now:%H:%M} Octopus slot booked in the window '
                      f'({", ".join(f"{a.astimezone(LDN):%H:%M}-{b.astimezone(LDN):%H:%M}" for a, b in hits)}); keeping Eco+')
                want = ECO_PLUS
    ok = set_mode(want)
    print(f'{now:%H:%M} zappi -> {"Stop" if want == STOP else "Eco+"}: {"ok" if ok else "FAILED"}')
    if not ok:
        sys.exit(f'ALERT: zappi did not switch to {"Stop" if want == STOP else "Eco+"}. Check the myenergi app.')


if __name__ == '__main__':
    main()
