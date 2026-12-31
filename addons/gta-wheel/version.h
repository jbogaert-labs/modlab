#pragma once
#define VERSION "1.0"
#define VERSION_TEXT L"1.0"
#define VERSION_NUMBERS 1, 0, 0, 0
// Force feedback is built and tested with a made-up wheel, but not yet proven safe on a real one. Until then the programs that are
// shipped cannot turn it on: they never open the motor of a wheel. The tests are built with 1.
#ifndef FORCE_FEEDBACK
#define FORCE_FEEDBACK 0
#endif
