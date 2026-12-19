from django.shortcuts import render

SUPPORT_EMAIL = "contact@demohameeda.com"
SUPPORT_PHONE = "+91 91420 97000"
LEGAL_OPERATOR = "Shiana (Proprietor), trading as Atlas Global Ventures"
BUSINESS_ADDRESS = (
    "Ground & Basement, Plot No. 1253, Sector 118, Golf Link Market, "
    "Mohali, SAS Nagar, Punjab - 160055, India"
)
GSTIN = "03BFEPS1664C2ZR"
EFFECTIVE_DATE = "12 November 2026"


PAGES = {
    "about": {
        "title": "About Hameeda",
        "description": "Learn how Hameeda helps businesses manage customer conversations and follow-ups.",
        "sections": [
            ("What is Hameeda?", [
                "Hameeda is a customer-conversation and workflow platform designed to help businesses manage incoming enquiries, respond more consistently, and stay on top of follow-ups.",
                "Depending on the features enabled on an account, Hameeda can connect supported communication channels, organize conversations, and use AI-assisted tools to help teams work more efficiently.",
            ]),
            ("What we aim to do", [
                "Our aim is to make customer communication easier to manage by bringing useful workflows and conversation context into one place.",
            ]),
            ("Your control", [
                "You remain responsible for the accounts and communication channels you connect, the messages you send, and the permissions you grant to Hameeda.",
            ]),
        ],
    },
    "privacy": {
        "title": "Privacy Policy",
        "description": "How Hameeda collects, uses, stores, and protects information.",
        "sections": [
            ("1. Scope", [
                "This Privacy Policy applies to the Hameeda website, application, and related services. It explains how information is handled when you visit our website, create an account, or connect a supported third-party service.",
            ]),
            ("2. Information we may process", [
                "Account information: such as your name, email address, login credentials (stored in protected form), and account preferences.",
                "Connected-channel information: when you choose to connect a service such as Gmail, Instagram, or WhatsApp, we process the information and permissions needed to provide the feature you requested. This may include account identifiers, profile details, message content, conversation metadata, and authorization tokens.",
                "Content you provide: information, instructions, settings, files, or other content you submit through the application.",
                "Usage and technical information: such as feature activity, timestamps, device/browser information, diagnostic logs, and security events.",
            ]),
            ("3. How we use information", [
                "To create and maintain accounts, authenticate users, and provide the features they request.",
                "To retrieve, display, organize, and respond to communications on connected channels when the user has authorized those actions.",
                "To provide AI-assisted classification, drafting, and workflow features where enabled.",
                "To maintain security, prevent abuse, troubleshoot issues, improve reliability, and comply with applicable legal obligations.",
            ]),
            ("4. AI processing and service providers", [
                "Some features may send relevant text or other input to an AI service provider to generate a response, summary, classification, or other requested output. The information sent depends on the feature you use.",
                "We may use hosting, database, email delivery, analytics, and AI infrastructure providers to operate Hameeda. These providers process information on our behalf or as described in their own terms and privacy policies. We do not state that every provider has the same retention or training practices; please review the applicable provider terms.",
            ]),
            ("5. Third-party integrations", [
                "When you connect Google, Meta, Instagram, WhatsApp, or another third-party service, that service's own terms and privacy policy also apply. You can revoke an integration through the relevant third-party account settings. Disconnecting an integration may stop future access but does not automatically erase information already stored in Hameeda.",
                "Hameeda's use and transfer of information received from Google APIs will adhere to the Google API Services User Data Policy, including the Limited Use requirements.",
            ]),
            ("6. Sharing", [
                "We do not sell personal information. We may disclose information to service providers needed to operate Hameeda, when you direct us to do so, to protect rights and security, or when disclosure is required by law.",
            ]),
            ("7. Retention and deletion", [
                "We retain information for as long as needed to provide the service, meet legitimate operational needs, resolve disputes, and comply with legal obligations. Retention periods can vary by information type and feature.",
                "To request deletion of your Hameeda account or associated data, contact us using the details in the Contact section. Include the account email and identify the data or connected account concerned. We may need to verify your request. We will handle valid requests subject to applicable law and any information we are legally required to retain.",
            ]),
            ("8. Security", [
                "We use reasonable technical and organizational safeguards intended to protect information. No internet transmission or storage system can be guaranteed to be completely secure.",
            ]),
            ("9. Your choices and rights", [
                "You can manage account details and connected integrations through the application and relevant third-party services. Depending on your location, you may have rights to access, correct, export, or request deletion of personal information, subject to applicable law.",
            ]),
            ("10. Children", [
                "Hameeda is intended for business and general users and is not designed for children under the age at which they can independently consent to data processing under applicable law.",
            ]),
            ("11. Changes", [
                "We may update this policy from time to time. The updated version will be published on this page with a revised effective date.",
            ]),
        ],
    },
    "terms": {
        "title": "Terms of Service",
        "description": "The terms that apply when you access or use Hameeda.",
        "sections": [
            ("1. Acceptance", [
                "By accessing or using Hameeda, you agree to these Terms of Service. If you do not agree, do not use the service.",
            ]),
            ("2. The service", [
                "Hameeda provides tools for managing customer conversations, connected communication channels, follow-ups, and AI-assisted workflows. Features may change, be limited, or be unavailable from time to time.",
            ]),
            ("3. Accounts and security", [
                "You must provide accurate account information, keep your login credentials secure, and promptly notify us if you suspect unauthorized access. You are responsible for activity carried out through your account.",
            ]),
            ("4. Connected accounts and permissions", [
                "You may connect third-party accounts only if you are authorized to do so. You are responsible for obtaining any permissions and notices required from your organization, customers, or other affected individuals.",
                "Your use of Google, Meta, Instagram, WhatsApp, and other integrations is also subject to the applicable third-party terms and policies. You may disconnect an integration at any time through the available controls or the third-party service.",
            ]),
            ("5. Acceptable use", [
                "You must not use Hameeda to violate laws, send unlawful or unsolicited communications, infringe intellectual property or privacy rights, distribute malware, attempt unauthorized access, or interfere with the service or its security.",
                "You must comply with the messaging, consent, rate-limit, and platform policies of every connected service.",
            ]),
            ("6. AI-generated content", [
                "AI-generated replies, summaries, classifications, and recommendations may be inaccurate, incomplete, or inappropriate. You are responsible for reviewing outputs and deciding whether to use or send them. Do not rely on AI output as legal, medical, financial, or other professional advice.",
            ]),
            ("7. Your content", [
                "You retain rights you hold in content you submit. You grant Hameeda the limited permission necessary to process that content to provide, secure, and maintain the features you use.",
            ]),
            ("8. Availability and changes", [
                "We may update, suspend, or discontinue features to maintain or improve the service, address security issues, or comply with legal requirements. We will make reasonable efforts to avoid unnecessary disruption.",
            ]),
            ("9. Disclaimer and limitation", [
                "To the extent permitted by applicable law, Hameeda is provided on an as-available basis without warranties that the service will be uninterrupted, error-free, or suitable for every purpose. To the extent permitted by law, we are not liable for indirect, incidental, special, or consequential loss arising from use of the service.",
            ]),
            ("10. Suspension and termination", [
                "We may restrict or suspend access where reasonably necessary to protect the service, enforce these Terms, address misuse, or comply with law. You may stop using Hameeda and request account/data deletion as described in the Privacy Policy.",
            ]),
            ("11. Changes to these terms", [
                "We may revise these Terms from time to time. Continued use after revised Terms are published means you accept the updated Terms, to the extent permitted by law.",
            ]),
            ("12. Contact", [
                f"For questions about these Terms, contact us at {SUPPORT_EMAIL} or {SUPPORT_PHONE}.",
            ]),
        ],
    },
    "contact": {
        "title": "Contact Us",
        "description": "Get in touch with the Hameeda team for product, account, or privacy support.",
        "sections": [
            ("Support", [
                f"For product support, account questions, integration issues, or feedback, email us at {SUPPORT_EMAIL} or call {SUPPORT_PHONE}.",
                "For privacy or data-deletion requests, use the subject line ‘Privacy Request’ and include the email address associated with your Hameeda account. Do not send passwords or access tokens.",
            ]),
            ("Business information", [
                "Service / Brand: Hameeda",
                f"Legal name: {LEGAL_OPERATOR}",
                "Trade name: Atlas Global Ventures",
                f"GSTIN: {GSTIN}",
                f"Principal place of business: {BUSINESS_ADDRESS}",
                f"Email: {SUPPORT_EMAIL}",
                f"Phone: {SUPPORT_PHONE}",
            ]),
        ],
    },
    "data-deletion": {
        "title": "User Data Deletion",
        "description": "How to request deletion of your Hameeda account and associated information.",
        "sections": [
            ("Request deletion", [
                f"To request deletion of your Hameeda account and associated personal information, email {SUPPORT_EMAIL} with the subject ‘Data Deletion Request’.",
                "Send the request from the email address associated with your Hameeda account, or include enough information for us to verify account ownership. Never include your password, OAuth access token, or other secret credentials.",
            ]),
            ("What happens next", [
                "We will verify the request and may contact you if we need additional information. After verification, we will delete or anonymize information associated with the account within a reasonable period, subject to applicable legal, security, and record-keeping requirements.",
                "You should also revoke Hameeda's access from the connected Google or Meta account settings. Revoking third-party access prevents future access but is separate from submitting a deletion request to Hameeda.",
            ]),
            ("Need help?", [
                f"If you cannot access your account or need help identifying connected data, contact {SUPPORT_EMAIL} or call {SUPPORT_PHONE}.",
            ]),
        ],
    },
    "cookies": {
        "title": "Cookie Policy",
        "description": "Information about cookies and similar technologies used by Hameeda.",
        "sections": [
            ("What are cookies?", [
                "Cookies are small files stored by your browser. Similar technologies may be used to maintain sessions, remember preferences, and help protect the website.",
            ]),
            ("How we use them", [
                "Hameeda may use essential cookies for login sessions, security, and core website functionality. If optional analytics or advertising technologies are introduced, this policy should be updated to describe them and any consent choices provided.",
            ]),
            ("Managing cookies", [
                "You can control or delete cookies through your browser settings. Blocking essential cookies may prevent login or other parts of Hameeda from working correctly.",
            ]),
        ],
    },
}


def legal_page(request, slug):
    page = PAGES.get(slug)
    if page is None:
        from django.http import Http404
        raise Http404("Page not found")

    context = {
        "page": page,
        "effective_date": EFFECTIVE_DATE,
        "support_email": SUPPORT_EMAIL,
        "support_phone": SUPPORT_PHONE,
    }
    return render(request, "legal/page.html", context)


def about(request):
    return legal_page(request, "about")


def privacy_policy(request):
    return legal_page(request, "privacy")


def terms_of_service(request):
    return legal_page(request, "terms")


def contact(request):
    return legal_page(request, "contact")


def data_deletion(request):
    return legal_page(request, "data-deletion")


def cookie_policy(request):
    return legal_page(request, "cookies")