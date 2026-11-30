# zappi-window

Puts the myenergi zappi into **Stop from 21:00 to 23:30 UK time** (while the Fox battery exports to the grid), then back to **Eco+** until 03:00. Outside those times it leaves the zappi alone.

Runs every 10 minutes in the evening on GitHub Actions. Needs repository secrets `MYENERGI_HUB` (hub serial) and `MYENERGI_KEY` (myenergi API key).

Manual run: Actions > Zappi evening window > Run workflow, command `status`, `set eco` or `set stop`.
