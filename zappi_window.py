"""Zappi evening window.

Puts the zappi into Stop from 21:00 to 23:30 UK time (covering the Fox battery's evening export
to the grid), and back into Eco+ afterwards, so the zappi can't divert battery power into the car.
The battery schedule is never changed.

Usage:
  zappi_window.py tick      # run every 10 min from 20:00 to 01:00 UK time (any runner)
  zappi_window.py status    # print zappi mode, Fox window and Octopus control state; changes nothing
  zappi_window.py set eco|stop   # one-off manual switch (used for the supervised test)

tick logic (stateless, safe to run late or repeatedly):
  * 21:00 to 23:30  -> make sure zappi is Stop
  * 23:30 to 03:00  -> make sure zappi is Eco+ (restore)
  * any other time                                 -> do nothing (your manual changes are left alone)
  * every switch is read back; if the zappi is still wrong after 3 tries, exit 1 so the
    runner sends an alert.

Env vars (secrets): MYENERGI_HUB, MYENERGI_KEY, MYENERGI_SERVER (default s18.myenergi.net)
Zappi modes: 1 Fast, 2 Eco, 3 Eco+, 4 Stop.
"""
import datetime as dt, json, os, sys, time, urllib.request
from zoneinfo import ZoneInfo

LDN = ZoneInfo('Europe/London')
STOP, ECO_PLUS = 4, 3
STOP_FROM, STOP_UNTIL = dt.time(21, 0), dt.time(23, 30)
RESTORE_UNTIL = 3     # keep enforcing Eco+ until 03:00

HUB, KEY = os.environ['MYENERGI_HUB'], os.environ['MYENERGI_KEY']
SRV = os.environ.get('MYENERGI_SERVER', 's18.myenergi.net')

_pm = urllib.request.HTTPPasswordMgrWithDefaultRealm()
_pm.add_password(None, f'https://{SRV}', HUB, KEY)
_me = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(_pm))


def zappi():
    return json.load(_me.open(f'https://{SRV}/cgi-jstatus-Z{HUB}', timeout=30))['zappi'][0]


def set_mode(want):
    for _ in range(3):
        if zappi().get('zmo') == want:
            return True
        _me.open(f'https://{SRV}/cgi-zappi-mode-Z{HUB}-{want}-0-0-0000', timeout=30).read()
        time.sleep(15)
    return zappi().get('zmo') == want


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
        return
    if cmd == 'set':
        want = {'eco': ECO_PLUS, 'stop': STOP}[sys.argv[2]]
    else:  # tick
        want = desired(now)
        if want is None:
            print(f'{now:%H:%M} outside the window; leaving the zappi alone')
            return
    ok = set_mode(want)
    print(f'{now:%H:%M} zappi -> {"Stop" if want == STOP else "Eco+"}: {"ok" if ok else "FAILED"}')
    if not ok:
        sys.exit(f'ALERT: zappi did not switch to {"Stop" if want == STOP else "Eco+"}. Check the myenergi app.')


if __name__ == '__main__':
    main()
