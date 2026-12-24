from app import deliver


def run(timeout):
    sent, inbox = set(), []

    def send(key):
        nonlocal timeout
        if timeout:
            timeout = False
            raise TimeoutError
        inbox.append(key)

    try:
        deliver(7, sent, send)
    except TimeoutError:
        deliver(7, sent, send)
    deliver(7, sent, send)
    return inbox
