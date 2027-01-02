#!/bin/bash
# main8.sh: ten n24-base agents, 96 worlds, one rule each; every node takes four tests at a time from one list
cd $HOME/noita/night; mkdir -p s7 s7/claim-$CLAIM; export SINGULARITYENV_WORLDS=96
L=(); for s in 0 1 2 3 4 5 6 7 8 9; do for a in $ARMS; do L+=($a:$s); done; done; for s in 9 8 7 6 5 4 3 2 1 0; do for a in $THEN; do L+=($a:$s); done; done
work() { for l in "${L[@]}"; do a=${l%:*}; s=${l#*:}; n=n24-$a-s$s; [ -e s7/$n.done ] && continue; mkdir s7/claim-$CLAIM/$n 2>/dev/null || continue
  sp=$a; ru=; [ $a = retreat ] && { sp=none; ru=$RETREAT; }
  SINGULARITYENV_SPARE=$sp SINGULARITYENV_RULE=$ru timeout 5400 bash gate.sh $HOME/noita/n24 /w/$([ $a = retreat ] && echo study7m.py || echo study7.py) /w/s7/$n.jsonl /repo/output/runs/night/n24-base-s$s > s7/$n.out 2>&1 < /dev/null; c=$?
  k=$(grep -c '"world"' s7/$n.jsonl); [ $c = 0 ] && [ $k = 96 ] && touch s7/$n.done; echo "$(date +%T) $(hostname) $n exit $c, $k lives"; done; }
for i in 1 2 3 4; do ( work ) & sleep 3; done; wait
