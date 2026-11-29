"""Bounded CPU work inside the caller's existing build cgroup and lock."""
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
import os

def worker_count():
 return max(1,min(2,int(os.environ.get('ORE_WORKERS','2'))))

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
