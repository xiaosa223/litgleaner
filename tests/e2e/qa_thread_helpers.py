from litgleaner.application import qa, qa_threads


def paper_thread(ctx, paper_id):
    threads = qa_threads.list_threads(ctx, "paper", paper_id)
    return threads[0] if threads else qa_threads.create(ctx, "paper", paper_id)


def queue_on_paper(ctx, paper_id, *args, **kwargs):
    return qa.queue(ctx, paper_thread(ctx, paper_id).id, *args, **kwargs)


def paper_history(ctx, paper_id, limit=50):
    return qa.history(ctx, paper_thread(ctx, paper_id).id, limit)
