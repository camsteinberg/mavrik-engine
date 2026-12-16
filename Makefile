# Builds the engine into $(WORK)/out.
#
#   make        build the engine
#   make check  run the test suite on it
#   make dist   package the tested engine as a .tar.xz with its SHA-256

WORK ?= work

.PHONY: all check dist

all:
	bash scripts/build.sh "$(WORK)"
	bash scripts/assemble.sh "$(WORK)"

check:
	bash scripts/gates.sh "$(WORK)"

dist:
	bash scripts/pack.sh "$(WORK)"
