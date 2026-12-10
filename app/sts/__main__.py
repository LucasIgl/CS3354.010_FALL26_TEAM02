"""Run STS:  python -m sts   (dashboard on http://127.0.0.1:5000)

Starts the web server and the Irrigation Service background jobs
(hourly weather retrieval, notification generation, waterings on time).
"""

import os

from sts import create_app

app = create_app()
app.background.start()
app.run(host="127.0.0.1", port=int(os.environ.get("STS_PORT", "5000")), threaded=True, use_reloader=False)
