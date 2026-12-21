CXX ?= c++
BASE := -std=c++20 -Wall -Wextra -Werror -pedantic
OPT := -O3 -DNDEBUG -fno-ipa-icf
SOURCES := benchmark.cpp dynamic.cpp components.hpp runtime.hpp ../generated/protocol.hpp

.PHONY: all test sanitize clean
all: build/benchmark build/check

build:
	mkdir -p build

build/benchmark: $(SOURCES) | build
	$(CXX) $(BASE) $(OPT) -c benchmark.cpp -o build/benchmark.o
	$(CXX) $(BASE) $(OPT) -c dynamic.cpp -o build/dynamic.o
	$(CXX) $(OPT) build/benchmark.o build/dynamic.o -o $@

build/check: test.cpp components.hpp runtime.hpp ../observation/observe.hpp ../generated/protocol.hpp | build
	$(CXX) $(BASE) -O2 -DSEMANTISCOPE_OBSERVE test.cpp -o $@

test: build/check
	./build/check

sanitize: | build
	$(CXX) $(BASE) -O1 -g -DSEMANTISCOPE_OBSERVE -fsanitize=address,undefined -fno-omit-frame-pointer test.cpp -o build/check-sanitize
	./build/check-sanitize

clean:
	rm -rf build
