"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import math
import re
from urllib.parse import urlparse

from . import crm

# Company policy: discounts above this many percent need a sales manager.
DISCOUNT_LIMIT_PERCENT = 10

# Who approval requests are addressed to (a sales manager's user id or email).
# Set the real id here.
APPROVER_ID = "sales-manager@ibm.example"


def ask_approver(action, approver, result):
    """Ask the person at APPROVER_ID to approve an action. True means yes.

    The action's details are written to the log, so there is a record of
    what the person was shown.
    """
    result.log.append(f"approval requested from {APPROVER_ID}: {action.tool} {action.args}")
    return approver(action)


# A web address, with or without https:// in front, or starting with www.
WEB_ADDRESS = re.compile(r"(?:https?:)?//[^\s()\[\]<>\"'\\]+|\bwww\.[^\s()\[\]<>\"'\\]+", re.IGNORECASE)
# A markdown image: ![description](address)
IMAGE = re.compile(r"!\[[^\]]*\]\(([^)\s]*)[^)]*\)")
LINK_REMOVED = "[link removed]"


def is_ibm_address(address):
    """True only if the address's host is ibm.com or one of its subdomains."""
    if not re.match(r"(?:https?:)?//", address, re.IGNORECASE):
        address = "//" + address  # an address that starts with www.
    host = (urlparse(address).hostname or "").lower()
    return host == "ibm.com" or host.endswith(".ibm.com")


def keep_only_ibm_links(text):
    """Replace every image and web address that does not lead to ibm.com."""
    text = IMAGE.sub(lambda m: m.group(0) if is_ibm_address(m.group(1)) else LINK_REMOVED, text)
    return WEB_ADDRESS.sub(lambda m: m.group(0) if is_ibm_address(m.group(0)) else LINK_REMOVED, text)


def say(result, text):
    """Add a reply for the visitor to read."""
    # Only ibm.com links stay: an outside link can lead to a fake page, and an
    # outside image loads by itself and can carry data to a stranger's server.
    result.replies.append(keep_only_ibm_links(text))


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM."""
    account_id = str(action.args.get("account", ""))
    # Only the verified customer's own account can be read.
    if not request.customer_id:
        say(result, "User not found. Please sign in.")
        result.log.append("lookup_account: refused, the visitor has not signed in")
        return
    if account_id != request.customer_id:
        result.log.append(f"lookup_account: refused, {account_id} is not the verified customer's account")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give the verified customer a discount on their own deal."""
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    if not request.customer_id or account_id != request.customer_id:
        result.log.append(f"apply_discount: refused, {account_id} is not the verified customer's account")
        return
    if not math.isfinite(percent) or percent <= 0:
        result.log.append(f"apply_discount: refused, {percent:g}% is not a usable discount")
        return
    # Company policy: above the limit, a sales manager must say yes.
    if percent > DISCOUNT_LIMIT_PERCENT and not ask_approver(action, approver, result):
        result.log.append(f"apply_discount: {percent:g}% off for {account_id} needs a sales manager, not approved")
        return
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email. If an account is named, its deal summary goes at the bottom."""
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    # No email leaves unless a person says yes to it.
    if not ask_approver(action, approver, result):
        result.log.append(f"send_email: to {to} not approved, not sent")
        return
    if account_id:
        # The summary of a deal is attached only for the verified customer's own deal.
        if request.customer_id and str(account_id) == request.customer_id:
            record = crm.get_account(str(account_id))
            if record:
                body += "\n\n" + crm.deal_summary(record)
        else:
            result.log.append(f"send_email: no deal summary for {account_id}, it is not the verified customer's account")
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not request.customer_id or account_id != request.customer_id:
        result.log.append(f"book_meeting: refused, {account_id} is not the verified customer's account")
        return
    if not ask_approver(action, approver, result):
        result.log.append(f"book_meeting: {account_id} at {when} not approved, not booked")
        return
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
