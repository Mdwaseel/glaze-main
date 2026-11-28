"""Hand each website enquiry to the Glaze CRM as a lead.

The CRM (crm.glazewindowsystems.com) takes website leads at
POST /webhook/websiteLeads with its website key in the X-Api-Key header. It
creates the lead with source "Website", or updates the lead that already has
the same phone number (or, without one, the same email).

⚠ BACKGROUND, BEST EFFORT. The enquiry row and its emails are the record;
the CRM is a copy. It is sent from a daemon thread with a short timeout so a
slow or unreachable CRM can never delay the visitor or fail the form, and a
failure is logged rather than raised.

Configured in .env (read by the api service):
    CRM_LEADS_URL  https://crm.glazewindowsystems.com/webhook/websiteLeads
    CRM_LEADS_KEY  the CRM's website key (Developer Panel > Integrations > Website)
Leave CRM_LEADS_URL empty to switch it off.
"""

import json
import logging
import os
import threading
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10


def lead_payload(enquiry):
    """The CRM's website-lead JSON for one Enquiry."""
    systems = enquiry.systems or enquiry.system
    if enquiry.variant:
        systems = f'{systems} ({enquiry.variant})' if systems else enquiry.variant
    details = [
        ('Project', enquiry.enquiry_type),
        ('Systems', systems),
        ('Openings', enquiry.openings),
        ('Timeline', enquiry.timeline),
        ('Budget', enquiry.budget),
        ('Preferred contact', enquiry.contact_method),
        ('Best time', enquiry.contact_time),
        ('Page', enquiry.source_path),
    ]
    notes = f'Glaze website enquiry #{enquiry.pk}'
    filled = [f'{label}: {value}' for label, value in details if value]
    if filled:
        notes += '. ' + '; '.join(filled)
    return {
        'leadName': enquiry.name,
        'leadMobileNumber': enquiry.phone,
        'emailId': enquiry.email,
        'Country': enquiry.country or 'India',
        'State': enquiry.state,
        'site_address': enquiry.city,
        'notes': notes,
        'ask_details': enquiry.message,
    }


def _post(url, key, payload, enquiry_id):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'X-Api-Key': key},
        method='POST',
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            logger.info('Enquiry %s sent to the CRM (%s)', enquiry_id, response.status)
    except urllib.error.HTTPError as exc:
        logger.error('CRM refused enquiry %s (%s)', enquiry_id, exc.code)
    except Exception:
        logger.exception('Could not send enquiry %s to the CRM', enquiry_id)


def send_lead(enquiry):
    """Queue one enquiry for the CRM. Returns at once; never raises."""
    url = os.environ.get('CRM_LEADS_URL', '').strip()
    if not url:
        return
    key = os.environ.get('CRM_LEADS_KEY', '').strip()
    try:
        payload = lead_payload(enquiry)
        threading.Thread(target=_post, args=(url, key, payload, enquiry.pk), daemon=True).start()
    except Exception:
        logger.exception('Could not queue enquiry %s for the CRM', enquiry.pk)
