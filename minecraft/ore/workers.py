"""Bounded CPU work inside the caller's existing build cgroup and lock."""
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
import os

def worker_count():
 # The host has 8 vCPU: allow up to cores-1 workers instead of a hard cap of 2.
 # Each worker forks the immutable manifest, so memory stays bounded per worker.
 cores=max(1,(os.cpu_count() or 2)-1)
 return max(1,min(cores,int(os.environ.get('ORE_WORKERS','2'))))

def iter_jobs(fn,items,initializer,initargs):
 count=worker_count()
 if count==1:
  initializer(*initargs)
  for item in items:yield fn(item)
  return
 # fork shares the immutable manifest/nav; only two jobs per worker are queued.
 with ProcessPoolExecutor(max_workers=count,mp_context=get_context('fork'),initializer=initializer,initargs=initargs) as pool:
  pending=deque();items=iter(items)
  for _ in range(count*2):
   try:pending.append(pool.submit(fn,next(items)))
   except StopIteration:break
  while pending:
   yield pending.popleft().result()
   try:pending.append(pool.submit(fn,next(items)))
   except StopIteration:pass
