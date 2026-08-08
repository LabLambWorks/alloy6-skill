module legacy/web

open util/ordering[State] as st

sig User {}
one sig Eve extends User {}

one sig WebApp {
  passwordOwner: User
}

sig State {
  actor: lone User,
  loggedIn: set User,
  purchased: set User
}

pred login[pre, post: State, u: User] {
  post.actor = u
  post.loggedIn = pre.loggedIn + u
  post.purchased = pre.purchased
}

pred buy[pre, post: State, u: User] {
  u in pre.loggedIn
  post.actor = u
  post.loggedIn = pre.loggedIn
  post.purchased = pre.purchased + u
}

fact Trace {
  no st/first.actor
  no st/first.loggedIn
  no st/first.purchased
  all s: State - st/last |
    (some u: User | login[s, s.next, u] or buy[s, s.next, u])
}

assert Evil {
  all s: State | s.actor != Eve
}

run Attack { some s: State | Eve in s.purchased } for 4 but exactly 4 State
check Evil for 4 but exactly 4 State
