CXXFLAGS += -std=c++17 -fPIC -Wall -Wextra $(shell pkg-config --cflags Qt6Widgets sqlite3)
.PHONY: all test
all: libroadqt.a
	blood build -o roadscan

libroadqt.a: qt.o platform.o
	$(AR) rcs $@ $^

test: all
	blood test --engine native
	blood check
	blood lint
	python3 ../tests/native_integration.py
	bash ../tests/native_ui.sh
