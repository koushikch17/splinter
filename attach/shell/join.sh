#!/bin/bash
# join.sh SOURCE OUT shell | brain NAME : what build.sh of the joined module would do
set -e; h=$(dirname "$0"); s=$(mktemp -d); cp -r $1/. $s/
python3 $h/repair/add.py $s $3; [ -z "$EDIT" ] || sh -c "cd $s && $EDIT"
python3 $h/live/split.py $s $2 $3 $4
[ $3 = brain ] || echo 'ccflags-y += -DVIRTAX_REPAIR' >> $2/Kbuild; rm -rf $s
