def deliver(key, sent, send):
    if key in sent:
        return
    send(key)
    sent.add(key)
