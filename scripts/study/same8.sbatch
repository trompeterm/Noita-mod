#!/bin/bash
#SBATCH --job-name=same8
#SBATCH --partition=batch
#SBATCH --nodes=1
#SBATCH --cpus-per-task=32
#SBATCH --mem=96G
#SBATCH --time=01:15:00
#SBATCH --output=s8/same8-%j.out
# same8: the old and the new test script on one trained agent, same tuning worlds
cd $HOME/noita/night; export SINGULARITYENV_WORLDS=24 SINGULARITYENV_FIRST=970000
( timeout 4000 bash gate8.sh $HOME/noita/n24 /w/study7m.py /w/s8/old-s0.jsonl /runs/n24-base-s0 > s8/old-s0.out 2>&1; echo "old exit $? lives $(grep -c world s8/old-s0.jsonl)" ) &
sleep 5
( timeout 4000 bash gate8.sh $HOME/noita/experts /w/study8.py /w/s8/new-s0.jsonl /runs/n24-base-s0 > s8/new-s0.out 2>&1; echo "new exit $? lives $(grep -c world s8/new-s0.jsonl)" ) &
wait
