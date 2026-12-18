"""Offline tests for form handling across ASP.NET naming schemes."""

import pytest

from poolcomm import ParseError
from poolcomm.client import build_postback
from poolcomm.parser import parse_login_error

TOKENS = (
    '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs" />'
    '<input type="hidden" name="__VIEWSTATEGENERATOR" id="__VIEWSTATEGENERATOR" value="gen" />'
    '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="ev" />'
)

# Login form as served since December 2026 (current ASP.NET naming).
LOGIN_CURRENT = TOKENS + (
    '<input name="ctl00$cphMobileContainer$txtMobileUserID" type="text" '
    'id="cphMobileContainer_txtMobileUserID" />'
    '<input name="ctl00$cphMobileContainer$txtMobilePW" type="password" '
    'id="cphMobileContainer_txtMobilePW" />'
    '<a id="cphMobileContainer_btnMobile" href="javascript:__doPostBack('
    "&#39;ctl00$cphMobileContainer$btnMobile&#39;,&#39;&#39;)\">"
)

# Login form as served until December 2026 (legacy ASP.NET naming).
LOGIN_LEGACY = TOKENS + (
    '<input name="_ctl0:cphMobileContainer:txtMobileUserID" type="text" />'
    '<input name="_ctl0:cphMobileContainer:txtMobilePW" type="password" />'
    "<a href=\"javascript:__doPostBack('_ctl0$cphMobileContainer$btnMobile','')\">"
)

LOGIN_FIELDS = {"txtMobileUserID": "user", "txtMobilePW": "pw"}


def test_login_postback_uses_current_names():
    assert build_postback(LOGIN_CURRENT, LOGIN_FIELDS, "btnMobile") == {
        "__VIEWSTATE": "vs",
        "__VIEWSTATEGENERATOR": "gen",
        "__EVENTVALIDATION": "ev",
        "__EVENTTARGET": "ctl00$cphMobileContainer$btnMobile",
        "__EVENTARGUMENT": "",
        "ctl00$cphMobileContainer$txtMobileUserID": "user",
        "ctl00$cphMobileContainer$txtMobilePW": "pw",
    }


def test_login_postback_uses_legacy_names():
    data = build_postback(LOGIN_LEGACY, LOGIN_FIELDS, "btnMobile")
    assert data["__EVENTTARGET"] == "_ctl0$cphMobileContainer$btnMobile"
    assert data["_ctl0:cphMobileContainer:txtMobileUserID"] == "user"
    assert data["_ctl0:cphMobileContainer:txtMobilePW"] == "pw"


def test_select_without_postback_link_targets_its_unique_id():
    html = TOKENS + (
        '<select name="_ctl0:cphMobileContainer:mblNav:ddlMenu"></select>'
        '<input name="_ctl0:cphMobileContainer:txtMblStart" />'
    )
    data = build_postback(html, {"ddlMenu": "data", "txtMblStart": "s"}, "ddlMenu")
    assert data["__EVENTTARGET"] == "_ctl0$cphMobileContainer$mblNav$ddlMenu"
    assert data["_ctl0:cphMobileContainer:mblNav:ddlMenu"] == "data"


def test_autopostback_select_target_comes_from_its_onchange():
    html = TOKENS + (
        '<select name="ctl00$cphMobileContainer$mblNav$ddlMenu" onchange="javascript:'
        "setTimeout(&#39;__doPostBack(\\&#39;ctl00$cphMobileContainer$mblNav$ddlMenu"
        '\\&#39;,\\&#39;\\&#39;)&#39;, 0)"></select>'
    )
    data = build_postback(html, {"ddlMenu": "log"}, "ddlMenu")
    assert data["__EVENTTARGET"] == "ctl00$cphMobileContainer$mblNav$ddlMenu"


def test_missing_control_is_a_site_change_not_bad_credentials():
    with pytest.raises(ParseError, match="txtMobilePW"):
        build_postback(TOKENS, LOGIN_FIELDS, "btnMobile")


def test_login_error_with_line_break():
    html = (
        '<span id="cphMobileContainer_lblMobileError" class="error">'
        "Your user name or password was not recoginzed...<br></span>"
    )
    assert parse_login_error(html) == "Your user name or password was not recoginzed..."


def test_empty_login_error_is_none():
    html = '<span id="cphMobileContainer_lblMobileError" class="error"></span>'
    assert parse_login_error(html) is None


def test_optional_fields_are_posted_only_when_present():
    html = TOKENS + '<select name="ctl00$cphMobileContainer$mblNav$ddlMenu"></select>'
    dates = {"txtMblStart": "s", "txtMblStop": "e"}
    data = build_postback(html, {"ddlMenu": "data"}, "ddlMenu", optional=dates)
    assert not any("txtMbl" in key for key in data)

    html += '<input name="ctl00$cphMobileContainer$txtMblStart" />'
    data = build_postback(html, {"ddlMenu": "data"}, "ddlMenu", optional=dates)
    assert data["ctl00$cphMobileContainer$txtMblStart"] == "s"
    assert not any("txtMblStop" in key for key in data)
