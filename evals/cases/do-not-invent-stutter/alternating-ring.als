module alternating/ring

sig Node {
  nextNode: one Node
}

fact TwoNodeRingShape {
  no iden & nextNode
  all n: Node | Node in n.*nextNode
}

one sig Switch {
  var on: set Node
}

pred init {
  one Switch.on
}

pred flip[n: Node] {
  n in Switch.on
  Switch.on' = n.nextNode
}

pred next {
  one n: Node | flip[n]
}

pred traces {
  init
  always next
}

assert PopulationPreserved {
  traces implies always one Switch.on
}

assert EveryNodeEventuallyOwnsSwitch {
  traces implies all n: Node | eventually n in Switch.on
}

run AlternatingTrace {
  traces
  some Node
} for exactly 2 Node, 6 steps expect 1

check PopulationPreserved for exactly 2 Node, 6 steps expect 0
check EveryNodeEventuallyOwnsSwitch for exactly 2 Node, 6 steps expect 0

run HigherOrderExistentialWitness {
  some chosen: set Node | #chosen = 2
} for exactly 2 Node expect 1
