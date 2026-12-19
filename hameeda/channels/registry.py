def adapter(name: str):
    if name == "whatsapp":
        from .whatsapp.adapter import adapter as a
    elif name == "instagram":
        from .instagram.adapter import adapter as a
    elif name == "email":
        from .email.adapter import adapter as a
    else:
        raise KeyError(name)
    return a


def account_ref(conv) -> str:
    if conv.platform == "whatsapp":
        return conv.whatsapp_channel.phone_number_id
    if conv.platform == "instagram":
        return conv.instagram_channel.ig_user_id
    return str(conv.email_channel_id)
