def dispatch(queue, send):
    job = queue.pop(0)
    try:
        send(job)
    except OSError:
        queue.insert(0, job)
        raise
