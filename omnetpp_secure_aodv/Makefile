# Build script for OMNeT++ 6.2.0 + INET 4.5.4
# Usage:
#   source <omnetpp-6.2.0>/setenv
#   export INET_ROOT=/path/to/inet4.5
#   make makefiles && make -j$(nproc)

INET_ROOT ?= ../../inet4.5

.PHONY: all makefiles clean

all:
	@if [ ! -f src/Makefile ]; then $(MAKE) makefiles; fi
	$(MAKE) -C src MODE=release

makefiles:
	cd src && opp_makemake -f --deep -O out -o omnetpp_secure_aodv \
		-KINET_PROJ=$(INET_ROOT) \
		-DINET_IMPORT \
		-I. -I$(INET_ROOT)/src \
		-L$(INET_ROOT)/src -lINET

clean:
	$(MAKE) -C src clean || true
	rm -rf src/out src/*_m.h src/*_m.cc
