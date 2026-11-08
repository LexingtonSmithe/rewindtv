"""The back office's JSON API (back-office design 3): one function per endpoint, JSON in, JSON out, library and
service calls only. `ROUTES` maps (method, path) to a function: a GET's takes the query ({name: value}), a POST's the
body (a dict); each returns (status, JSON-able answer). The endpoints come with back-office tasks 5 to 7.
"""

ROUTES = {}
