"""Authenticated recovery of a LAN key using the existing technical account."""

from __future__ import annotations

import http.cookiejar
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from quii_helper.cloud.http.xml import build_userauth_xml, userauth_password

from .const import (
    CONF_CAMERA_APP_ID,
    CONF_CAMERA_CLIENT_TYPE,
    CONF_CAMERA_OEM,
    CONF_CLOUD_AUTH_URL,
    CONF_CLOUD_CLIENT_UUID,
    DEFAULT_CAMERA_APP_ID,
    DEFAULT_CAMERA_CLIENT_TYPE,
    DEFAULT_CAMERA_OEM,
    DEFAULT_CLOUD_AUTH_URL,
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class AuthSession:
    """One cookie jar for the paired HTTPS upload and download requests."""

    def __init__(self, base_url: str):
        parts = urllib.parse.urlsplit(base_url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
        ):
            raise ValueError("Expected an HTTPS auth URL")
        self.url = base_url.rstrip("/") + "/auth/nologin;jus_duplex="
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies), _NoRedirect()
        )
        self.request("down")
        if not any(c.name.lower() == "jsessionid" for c in self.cookies):
            raise ValueError("Missing auth session cookie")

    def request(self, direction: str, payload: bytes | None = None) -> bytes:
        req = urllib.request.Request(
            self.url + direction,
            data=payload,
            headers={
                "Content-Type": "application/xml",
                "charset": "utf-8",
                "User-Agent": "okhttp/3.12.13",
            },
        )
        with self.opener.open(req, timeout=20) as response:
            body = response.read(262145)
        if len(body) > 262144:
            raise ValueError("Oversized auth response")
        return body

    def exchange(self, payload: bytes) -> ET.Element:
        body = self.request("up", payload)
        root = ET.fromstring(body if body.strip() else self.request("down"))
        if root.findtext("./header/result") != "0":
            raise ValueError("Cloud request rejected")
        return root


def fetch_stream_key(profile: dict, device_id: str) -> str:
    """Read just the stream key. Never register, rebind or modify the device."""
    session = AuthSession(profile.get(CONF_CLOUD_AUTH_URL, DEFAULT_CLOUD_AUTH_URL))

    def command(name, fields, content_class, seq, session_id=None):
        def build(node):
            for tag, value in fields.items():
                ET.SubElement(node, tag).text = value

        return session.exchange(
            build_userauth_xml(
                name,
                build,
                client_id=profile[CONF_CLOUD_CLIENT_UUID],
                oem=profile.get(CONF_CAMERA_OEM, DEFAULT_CAMERA_OEM),
                app_id=profile.get(CONF_CAMERA_APP_ID, DEFAULT_CAMERA_APP_ID),
                client_type=profile.get(
                    CONF_CAMERA_CLIENT_TYPE, DEFAULT_CAMERA_CLIENT_TYPE
                ),
                auth_version="",
                seq=seq,
                session_id=session_id,
                content_class=content_class,
            )
        )

    login = command(
        "login",
        {
            "account": profile["account"],
            "auth-code": "",
            "ip-region-id": "7",
            "password": userauth_password(profile["password"]),
            "auth-type": "0",
        },
        "com.quvii.qvweb.userauth.bean.request.LoginReqContent",
        1,
    )
    sid = login.findtext("./header/session/id") or login.findtext("./header/session")
    if not sid or not sid.strip():
        raise ValueError("Missing login session")
    root = command(
        "get-device-token",
        {"device-id": device_id},
        "com.quvii.qvweb.userauth.bean.request.DevDynamicPwdGetReqContent",
        0,
        sid,
    )
    key = root.findtext("./content/dataEncodeKey") or root.findtext(
        "./content/data-encode-key"
    )
    if not key or len(key.encode("utf-8")) != 32 or "\x00" in key:
        raise ValueError("Invalid stream key in response")
    return key
