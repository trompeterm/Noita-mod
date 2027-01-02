#!/bin/bash
# tunem.sh: the map retreat on the tuning worlds, four agents
cd $HOME/noita/night; export SINGULARITYENV_WORLDS=48 SINGULARITYENV_FIRST=970000
for l in none:map:s1 none:map:s3 none::s5 none:map:s5; do IFS=: read spare rule s <<< "$l"; n=tune-$spare$rule-$s
  { SINGULARITYENV_SPARE=$spare SINGULARITYENV_RULE=$rule timeout 3000 bash gate.sh $HOME/noita/n24 /w/study7m.py /w/s7/$n.jsonl /repo/output/runs/night/n24-base-$s > s7/$n.out 2>&1 < /dev/null; echo "$(date +%T) $n exit $?, $(wc -l < s7/$n.jsonl) lives"; } & sleep 2; done; wait
