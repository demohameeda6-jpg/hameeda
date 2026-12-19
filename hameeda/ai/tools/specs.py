def _fn(name, description, properties, required=()):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False},
        },
    }


SEARCH = _fn(
    "search_properties",
    "Search the agent's live inventory. Use when the customer asks for options that are not already in AVAILABLE INVENTORY, "
    "or changes their requirements. Returns matching listings with exact prices and links.",
    {
        "query": {"type": "string", "description": "What the customer wants, in English listing words"},
        "city": {"type": "string"},
        "areas": {"type": "array", "items": {"type": "string"}},
        "property_type": {"type": "string", "enum": ["apartment", "house", "villa", "plot", "commercial"]},
        "listing_type": {"type": "string", "enum": ["sale", "rent"]},
        "min_price": {"type": "number"},
        "max_price": {"type": "number"},
        "bedrooms": {"type": "integer"},
    },
    ["query"],
)

DETAILS = _fn(
    "get_property_details",
    "Full details of one listing by its ID (for example P123) from the inventory.",
    {"property_id": {"type": "string"}},
    ["property_id"],
)

AVAILABILITY = _fn(
    "check_visit_slots",
    "Free visit slots near a date. Use before proposing times.",
    {"date": {"type": "string", "description": "YYYY-MM-DD local date"}, "time": {"type": "string", "description": "HH:MM 24h, optional"}},
    ["date"],
)

BOOK = _fn(
    "book_visit",
    "Book a property visit. Call ONLY when you have date, time and name AND the customer clearly agreed to that exact slot.",
    {
        "date": {"type": "string", "description": "YYYY-MM-DD"},
        "time": {"type": "string", "description": "HH:MM 24h local"},
        "name": {"type": "string"},
        "phone": {"type": "string"},
        "email": {"type": "string"},
        "property_id": {"type": "string", "description": "ID like P123 from the inventory, if known"},
        "property": {"type": "string", "description": "Property title"},
        "notes": {"type": "string"},
    },
    ["date", "time", "name"],
)

RESCHEDULE = _fn(
    "reschedule_visit",
    "Move the customer's existing booked visit. Only after they clearly asked.",
    {"date": {"type": "string"}, "time": {"type": "string"}},
    ["date", "time"],
)

CANCEL = _fn("cancel_visit", "Cancel the customer's booked visit. Only after they clearly asked.", {"reason": {"type": "string"}})

UPDATE_CONTACT = _fn(
    "update_contact",
    "Save contact details the customer gave after a visit was booked.",
    {"name": {"type": "string"}, "phone": {"type": "string"}, "email": {"type": "string"}},
)

CALCULATOR = _fn(
    "find_calculator",
    "Find the exact link of a free calculator (EMI, affordability, stamp duty, rent vs buy, yield, area conversion...).",
    {"topic": {"type": "string"}},
    ["topic"],
)

HANDOVER = _fn(
    "handover_to_agent",
    "Alert the human agent and pass this chat to them. Use for negotiation/discount, questions you cannot answer from the "
    "inventory, an upset or confused customer, or a customer ready to buy/pay.",
    {
        "reason": {"type": "string", "enum": ["negotiation", "cant_answer", "upset", "ready"]},
        "summary": {"type": "string", "description": "Two short lines for the agent: who, budget, wants, why"},
    },
    ["reason", "summary"],
)

ALL = [SEARCH, DETAILS, AVAILABILITY, BOOK, RESCHEDULE, CANCEL, UPDATE_CONTACT, CALCULATOR, HANDOVER]
NAMES = {t["function"]["name"] for t in ALL}
SIDE_EFFECT_TOOLS = {"book_visit", "reschedule_visit", "cancel_visit", "update_contact", "handover_to_agent"}
