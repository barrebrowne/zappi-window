# zappi-window

Puts the myenergi zappi into **Stop from 21:00 to 23:30 UK time** (while the Fox battery exports to the grid), unless Octopus has booked a smart-charge slot in that window,, then back to **Eco+** until 03:00. Outside those times it leaves the zappi alone.

Runs every 10 minutes in the evening on GitHub Actions. Needs repository secrets `MYENERGI_HUB` (hub serial), `MYENERGI_KEY` (myenergi API key), `OCTOPUS_API_KEY` and `OCTOPUS_ACCOUNT`. Without the Octopus secrets it never switches to Stop.

Manual run: Actions > Zappi evening window > Run workflow, command `status`, `set eco` or `set stop`.
