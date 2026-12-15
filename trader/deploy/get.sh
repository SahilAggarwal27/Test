#!/bin/bash
# one-line installer:  wget https://raw.githubusercontent.com/SahilAggarwal27/Test/main/trader/deploy/get.sh && bash get.sh
set -e
apt-get install -y -qq git >/dev/null
if [ -d /root/Test/.git ]; then git -C /root/Test pull -q; else git clone -q https://github.com/SahilAggarwal27/Test /root/Test; fi
bash /root/Test/trader/deploy/install.sh
