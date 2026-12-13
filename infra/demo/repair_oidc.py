"""Repair only local demo web-client redirect settings in an existing realm."""
import json
from pathlib import Path

import httpx

BASE = "http://keycloak:8080"
CLIENT = "devknowledge-web"


def desired_client():
    realm = json.loads(Path("/demo/devknowledge-realm.json").read_text(encoding="utf-8"))
    return next(c for c in realm["clients"] if c["clientId"] == CLIENT)


def main():
    desired = desired_client()
    password = Path("/secrets/kcadmin/value").read_text(encoding="utf-8").strip()
    with httpx.Client(base_url=BASE, timeout=15, trust_env=False, follow_redirects=False) as http:
        login = http.post("/realms/master/protocol/openid-connect/token",
                          data={"grant_type":"password","client_id":"admin-cli",
                                "username":"admin","password":password})
        if login.status_code != 200:
            raise RuntimeError("Keycloak admin authentication failed; no changes made")
        headers = {"Authorization":"Bearer "+login.json()["access_token"]}
        listing = http.get("/admin/realms/devknowledge/clients",
                           params={"clientId":CLIENT}, headers=headers)
        listing.raise_for_status()
        matches = [c for c in listing.json() if c.get("clientId")==CLIENT]
        if len(matches)!=1:
            raise RuntimeError("Expected exactly one existing web client; no changes made")
        url = "/admin/realms/devknowledge/clients/"+matches[0]["id"]
        response = http.get(url,headers=headers)
        response.raise_for_status()
        current = response.json()
        # Refuse to modify any other kind of client; do not change security flags.
        if (current.get("clientId") != CLIENT or not current.get("publicClient")
                or not current.get("standardFlowEnabled")
                or current.get("directAccessGrantsEnabled")
                or current.get("implicitFlowEnabled")):
            raise RuntimeError("Unexpected OAuth client configuration; no changes made")
        attrs = dict(current.get("attributes") or {})
        attrs["pkce.code.challenge.method"] = "S256"
        attrs["post.logout.redirect.uris"] = desired["attributes"]["post.logout.redirect.uris"]
        changes = {"redirectUris":desired["redirectUris"],
                   "webOrigins":desired["webOrigins"],"attributes":attrs}
        if any(current.get(key)!=value for key,value in changes.items()):
            # Preserve client identity, protocol mappers, role mappings and every other setting.
            response = http.put(url,json={**current,**changes},headers=headers)
            response.raise_for_status()
        checked = http.get(url,headers=headers)
        checked.raise_for_status()
        after = checked.json()
        if (set(after.get("redirectUris",[]))!=set(changes["redirectUris"])
                or set(after.get("webOrigins",[]))!=set(changes["webOrigins"])
                or any(after.get("attributes",{}).get(k)!=attrs[k]
                       for k in ("pkce.code.challenge.method","post.logout.redirect.uris"))):
            raise RuntimeError("OIDC client verification failed")
    print("OIDC redirect configuration verified; existing users and data preserved",flush=True)


if __name__=="__main__":
    main()
