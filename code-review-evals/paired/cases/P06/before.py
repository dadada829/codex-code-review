def dispatch(queue, send):
    send(queue[0])
    queue.pop(0)
