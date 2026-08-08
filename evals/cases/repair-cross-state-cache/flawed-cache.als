module flawed/cache

sig Key {}

one sig Cache {
  var entries: set Key
}

fact EmptyForeverByAccident {
  no Cache.entries
}

pred put[k: Key] {
  k not in Cache.entries
  Cache.entries' = Cache.entries + k
}

pred evict[k: Key] {
  k in Cache.entries
  Cache.entries' = Cache.entries - k
}

pred stutter {
  let old = Cache.entries | after (Cache.entries = old)
}

pred next {
  (some k: Key | put[k]) or
  (some k: Key | evict[k]) or
  stutter
}

fact Traces {
  always next
}

assert EventuallyEmpty {
  eventually no Cache.entries
}

run PutSomething { eventually some Cache.entries } for 3 but 5 steps
check EventuallyEmpty for 3 but 5 steps
