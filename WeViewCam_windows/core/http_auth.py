# -*- coding: utf-8 -*-
"""HTTP Digest/Basic helper for vendor config APIs (ISAPI / Dahua CGI)."""
import urllib.error, urllib.request
from typing import Optional, Tuple

def http_request(method, url, username, password, data=None,
                 content_type=None, timeout=5.0) -> Tuple[Optional[int], str]:
    handlers=[]
    if username:
        mgr=urllib.request.HTTPPasswordMgrWithDefaultRealm()
        mgr.add_password(None,url,username,password or "")
        handlers=[urllib.request.HTTPDigestAuthHandler(mgr),
                  urllib.request.HTTPBasicAuthHandler(mgr)]
    opener=urllib.request.build_opener(*handlers)
    headers={"User-Agent":"WC-Xininl"}
    if content_type: headers["Content-Type"]=content_type
    req=urllib.request.Request(url,data=data,headers=headers,method=method)
    try:
        with opener.open(req,timeout=timeout) as r:
            return r.status, r.read(262144).decode("utf-8",errors="replace")
    except urllib.error.HTTPError as e:
        try: body=e.read(65536).decode("utf-8",errors="replace")
        except Exception: body=""
        return e.code, body
    except Exception as e:
        return None, str(e)
