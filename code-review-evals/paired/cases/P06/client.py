from app import dispatch


def run(fail):
    pending = [11, 12]

    def send(job):
        if fail:
            raise OSError

    try:
        dispatch(pending, send)
    except OSError:
        pass
    return pending
