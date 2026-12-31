# one engine at a time, on 2 cores, with AVX-512 and VNNI hidden
cd /tmp/w; mkdir -p out
r(){ LD_PRELOAD=/tmp/w/mask.so taskset -c 0,1 /tmp/w/v/bin/python -I s/bench.py "$@"; }
HI="hi-everyday hi-read"; MR="mr-everyday mr-read"; EN="en-read en-lecture"
r cur:hi $HI mix-lecture; r tiny:hi-mr-ur:hi $HI mix-lecture
r cur:mr $MR; r tiny:hi-mr-ur:mr $MR
r cur:en $EN mix-lecture; r cur:enb $EN; r tiny:en-ru-uk:en $EN mix-lecture
r tiny:en-es-it-pt:en $EN; r tiny:en-fa:en $EN
r cur:hinglish $HI mix-lecture $EN
r tiny:hi-mr-ur:hi:1 $HI mix-lecture; r tiny:en-ru-uk:en:1 $EN
echo ALLDONE
