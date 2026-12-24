def deliver(key, sent, send):
    if key in sent:
        return
    sent.add(key)
    send(key)
