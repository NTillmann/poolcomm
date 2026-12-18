# PoolComm Authentication & Navigation Technical Report

## Authentication

### Login Flow

1. **GET** login page to retrieve fresh form tokens
2. **POST** credentials with tokens
3. Server validates, sets session cookie, redirects to dashboard

### Login Endpoints

| Interface | URL | Method |
|-----------|-----|--------|
| Mobile | `/mobile/login.aspx` | POST |
| Desktop | `/Login.aspx` | POST |

### Required Form Fields

**Mobile Login:**
```
__VIEWSTATE          = <from page>
__VIEWSTATEGENERATOR = <from page>
__EVENTVALIDATION    = <from page>
__EVENTTARGET        = ctl00$cphMobileContainer$btnMobile
__EVENTARGUMENT      = (empty)
ctl00$cphMobileContainer$txtMobileUserID = <username>
ctl00$cphMobileContainer$txtMobilePW     = <password>
```

**Desktop Login:**
```
__VIEWSTATE          = <from page>
__VIEWSTATEGENERATOR = <from page>
__EVENTVALIDATION    = <from page>
ctl00$CPHColLeft$txtUserID   = <username>
ctl00$CPHColLeft$txtPassword = <password>
ctl00$CPHColLeft$cmdLogin.x  = <any int>
ctl00$CPHColLeft$cmdLogin.y  = <any int>
```

### Session Management

- **Cookie-based:** ASP.NET session cookie (`ASP.NET_SessionId`)
- **No token auth** or API keys
- **Session timeout:** Unknown (standard ASP.NET defaults likely ~20min idle)
- **Logout:** `/Logout.aspx` or `/mobile/Logout.aspx`

### ViewState Tokens

ASP.NET WebForms uses three hidden fields for request validation:

| Field | Purpose |
|-------|---------|
| `__VIEWSTATE` | Serialized page state (base64), changes per request |
| `__VIEWSTATEGENERATOR` | Page identifier hash |
| `__EVENTVALIDATION` | Validates which controls can trigger postback |

**Critical:** These tokens are page-specific and session-specific. You must:
1. Fetch the page first (GET)
2. Extract current token values
3. Include them in your POST

Reusing stale tokens causes: `"The state information is invalid for this page and might be corrupted"`

---

## Navigation

### Page Navigation Model

```
Login
  │
  └─► AccountUnits.aspx (Dashboard)
        │
        ├─► UnitDetail.aspx?UnitID=xxxxx
        │     │
        │     └─► [Dropdown sections via postback]
        │           ├── manage  (Unit settings)
        │           ├── log     (Alarm history)
        │           ├── survey  (Maintenance logs)
        │           ├── graph   (Charts)
        │           └── data    (Data report)
        │
        ├─► UpdateAccount.aspx (⚠️ broken)
        ├─► RegisterUnit.aspx
        ├─► TroubleShooting.aspx
        ├─► Instructions.aspx
        ├─► EmailTechSupport.aspx
        └─► Logout.aspx
```

### Navigation Methods

#### 1. Direct Links (standard GET)
```
GET /mobile/AccountUnits.aspx
GET /mobile/UnitDetail.aspx?UnitID=12345
GET /mobile/Instructions.aspx
```

#### 2. PostBack Navigation (buttons/links)

Many links use JavaScript postback instead of href:
```html
<a href="javascript:__doPostBack('ctl00$cphMobileContainer$btnMobile','')">Login</a>
```

To trigger these programmatically:
```
POST to current page URL
__EVENTTARGET = control_id (replace $ with $, or use : format)
__EVENTARGUMENT = (usually empty)
+ all __VIEWSTATE tokens
```

#### 3. Dropdown Section Switching

The Unit Detail page uses a dropdown to switch views:
```html
<select id="cphMobileContainer_mblNav_ddlMenu">
  <option value="manage">Manage Unit Details</option>
  <option value="log">Unit Warning Alarms</option>
  ...
</select>
```

To switch sections:
```
POST /mobile/UnitDetail.aspx?UnitID=12345
__EVENTTARGET = ctl00$cphMobileContainer$mblNav$ddlMenu
ctl00$cphMobileContainer$mblNav$ddlMenu = <section value>
+ tokens
```

### Control ID Patterns

ASP.NET derives each control's form name from its naming containers. The style
depends on the site's configuration, and PoolComm changed it in December 2026
(first seen failing 2026-12-14, during a site-wide "maintenance and system
upgrades" notice):

| Context | Current (since 2026-12) | Legacy (until 2026-12) |
|---------|-------------------------|------------------------|
| `name` attribute | `ctl00$cphMobileContainer$txtMobileUserID` | `_ctl0:cphMobileContainer:txtMobileUserID` |
| `__EVENTTARGET` | `ctl00$cphMobileContainer$btnMobile` | `_ctl0$cphMobileContainer$btnMobile` |
| `id` attribute | `cphMobileContainer_txtMobileUserID` | `cphMobileContainer_txtMobileUserID` |

A form posted with names the page does not use is silently ignored: the server
returns the login page with an empty error message. The client therefore never
hardcodes names; it reads them from the page it is about to post back
(`build_postback` in `client.py`) and treats a missing control, or a rejected
login without an error message, as a site change (`ParseError`), not as bad
credentials (`AuthenticationError`).

Names on the login pages were verified on 2026-12-17. Names on the pages behind
the login (unit detail, data, log, commands) are inferred from the same rule.

### Data Retrieval Actions

**"Get Data" Button** (fetch latest from controller):
```
__EVENTTARGET = ctl00$cphMobileContainer$unitMblCommands$list$ctl00$cmdMblUnit
```

**Date Range Filter** (for reports/graphs):
```
ctl00$cphMobileContainer$txtMblStart = 1/24/2026 5:00 AM
ctl00$cphMobileContainer$txtMblStop  = 1/31/2026 5:00 AM
__EVENTTARGET = ctl00$cphMobileContainer$cmdMblFilter
```

---

## Implementation Example (Python)

```python
import requests
import re

session = requests.Session()

def extract_tokens(html):
    """Extract ASP.NET form tokens from page HTML"""
    vs = re.search(r'id="__VIEWSTATE" value="([^"]*)"', html)
    vsg = re.search(r'id="__VIEWSTATEGENERATOR" value="([^"]*)"', html)
    ev = re.search(r'id="__EVENTVALIDATION" value="([^"]*)"', html)
    return {
        '__VIEWSTATE': vs.group(1) if vs else '',
        '__VIEWSTATEGENERATOR': vsg.group(1) if vsg else '',
        '__EVENTVALIDATION': ev.group(1) if ev else '',
    }

def login(username, password):
    """Authenticate and return session"""
    r = session.get('https://www.poolcomm.com/mobile/login.aspx')
    tokens = extract_tokens(r.text)
    
    data = {
        **tokens,
        '__EVENTTARGET': 'ctl00$cphMobileContainer$btnMobile',
        '__EVENTARGUMENT': '',
        'ctl00$cphMobileContainer$txtMobileUserID': username,
        'ctl00$cphMobileContainer$txtMobilePW': password,
    }
    
    r = session.post('https://www.poolcomm.com/mobile/login.aspx', data=data)
    return 'AccountUnits' in r.url  # True if login succeeded

def get_unit_section(unit_id, section):
    """Navigate to a unit detail section"""
    url = f'https://www.poolcomm.com/mobile/UnitDetail.aspx?UnitID={unit_id}'
    r = session.get(url)
    tokens = extract_tokens(r.text)
    
    data = {
        **tokens,
        '__EVENTTARGET': 'ctl00$cphMobileContainer$mblNav$ddlMenu',
        '__EVENTARGUMENT': '',
        'ctl00$cphMobileContainer$mblNav$ddlMenu': section,
    }
    
    return session.post(url, data=data)
```

---

## Security Observations

- No CSRF tokens beyond ViewState (ViewState serves this purpose)
- No rate limiting observed
- Credentials sent over HTTPS (good)
- Session cookie is `secure; HttpOnly; SameSite=Lax` (checked 2026-12-17)
- No 2FA/MFA
- Password field has `maxlength="100"`

---

*Report generated 2026-01-31*
