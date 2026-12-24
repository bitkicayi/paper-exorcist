def worker_init():
    # Each worker handles one page; nested thread pools only oversubscribe.
    cv2.setNumThreads(1)
    os.environ["OMP_THREAD_LIMIT"] = "1"


def rendered_pages(pages, args, work):
    """Yield (page, result or exception) of `work` in input order, working ahead in parallel."""
    args.page_jobs = max(1, min(args.jobs, len(pages)))
    if args.jobs == 1 or len(pages) <= 1:
        for index, (path, label) in enumerate(pages):
            try:
                yield (path, label), work(index, path, label, args)
            except Exception as exc:
                yield (path, label), exc
        return
    # The engine runs from stdin, so workers must be forked rather than spawned.
    context = multiprocessing.get_context("fork")
    pool = concurrent.futures.ProcessPoolExecutor(min(args.jobs, len(pages)), mp_context=context,
                                                  initializer=worker_init)
    try:
        queue = collections.deque()
        upcoming = iter(enumerate(pages))
        # Finished pages wait here as raw pixels, so keep the window just past the workers.
        for index, (path, label) in upcoming:
            queue.append(((path, label), pool.submit(work, index, path, label, args)))
            if len(queue) > args.jobs:
                break
        while queue:
            page, future = queue.popleft()
            try:
                outcome = future.result()
            except Exception as exc:
                outcome = exc
            for index, (path, label) in upcoming:
                queue.append(((path, label), pool.submit(work, index, path, label, args)))
                break
            yield page, outcome
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
