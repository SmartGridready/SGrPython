# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [unreleased]

### Added

- Modbus data types `enum` and `bitmap`, as unsigned integers with the size given by `numberOfRegisters`
  (1, 2 or 4 registers for 16, 32 or 64 bits); their entries define the device ordinals and masks
- Modbus data type `dateTime`, as epoch milliseconds in an `int64` (4 registers), as in SGrJava
- Modbus bitmap data points, as a `dict` of literal to `bool`: a literal is true if any bit of its mask is set;
  writing sets the bits of the true literals, unknown literals raise a `ValueError`
- Modbus dateTime data points, as `datetime` in UTC (naive values are taken as UTC);
  64-bit registers hold epoch milliseconds, smaller registers epoch seconds
- Modbus coils and discrete inputs use `bitRank` of the EID: if given, the bit address is register address x 16 + bitRank

### Changed

- updated `pymodbus` to 3.16
- write-only data points (data direction `W`) are not read: `get_value_async()` returns `None`,
  and `get_values_async()` of functional profiles and devices skips them
- Modbus enum data points accept only literals (strings) when writing; ordinals raise a `ValueError`
- Modbus enum, bitmap and dateTime data points ignore scaling factors and unit conversion
- REST and messaging share one response query evaluation (`utils/response_query.py`):
  - REST regular expressions substitute dynamic parameters `[[name]]` like the other query types
  - a messaging regular expression that does not match falls back to the plain payload with value mapping, like REST
  - plain (unqueried) values that are not numbers are no longer converted with the unit conversion multiplicator
    and are returned as is, instead of raising an error

### Removed

- unused dependency `Jinja2`

### Fixed

- Modbus coils are written (with Write Single Coil, waiting for the response); previously nothing was written
- Modbus coils and discrete inputs are read as `bool` from the first bit; previously the list of bits was returned,
  which made boolean data points always true. Only the Modbus type `boolean` is supported on coils and discrete inputs,
  other types log a warning when the device is built and raise a `ValueError` when reading or writing
- Modbus enum data points apply the `hexMask` of the enum before looking up the literal
- Modbus data points round values to the nearest integer (instead of rounding down) when writing to integer registers,
  also when the value becomes fractional through scaling or unit conversion, which previously failed in `pymodbus`
- Modbus data points of integer type return integers when reading, also when scaling or unit conversion
  makes the value fractional (rounded to the nearest integer)
- Modbus data points raise a `ValueError` naming the data point and the allowed range when writing a value
  that does not fit into the Modbus data type
- Modbus data points decode only the registers needed by the Modbus data type, instead of returning a list
  when `numberOfRegisters` is larger, and read the needed registers when it is smaller; both cases log a warning
- Modbus `int8` and `int8U` values are read from the low byte of the register (`int8` sign-extended),
  so that e.g. `0x00FF` reads as -1 for `int8`; `int8` is written sign-extended to 16 bits
- Modbus `boolean` values are read as `bool` and honor `trueValue` and `falseValue` of the EID when reading and writing;
  the strings `"true"`/`"false"` (case-insensitive) and `"1"`/`"0"` are written as booleans,
  other strings raise a `ValueError` instead of being written as true
- declaration library client uses `urllib` from the standard library instead of `requests`,
  which is not a dependency of the package, and its requests time out after 10 seconds
- messaging data points apply the unit conversion multiplicator also to values read with a response query
  (JMESPath expression, JSONata, regular expression, XPath), as they already do for plain messages
- device builder raises a `ValueError` naming the EID and the missing parameters,
  instead of a `KeyError`, when a configuration parameter without default value is not given in the properties
- REST data points apply the unit conversion multiplicator also to values read with a response query
- REST service calls apply their value mapping (`valueMapping`), which was ignored before
- REST write calls use the value mapping of the write call instead of the one of the read call
- REST service calls send the request body (`requestBody`), which was ignored before
- REST and messaging write boolean values as `true` and `false` (instead of `True` and `False`),
  so they match the generic values of value mappings, e.g. the Shelly relay is switched with `turn=on`
- REST data points without a read call (or write call) raise an error when reading (or writing),
  instead of sending a request without path; a data point with neither logs a warning
  (JMESPath expression, JSONata, regular expression, XPath), as they already do for plain responses


## [0.6.1] - 2026-10-28

### Fixed

- bumped `certifi` version due to vulnerability

## [0.6.0] - 2026-10-06

### Changed

- requires at least Python 3.10
- compatible up to Python 3.14
- updated `pymodbus` and other dependencies
- rewritten encoding and decoding of Modbus payload


## [0.5.2] - 2026-06-01

## Fixed

- Modbus write request expecting response
- Modbus string encoding and decoding improved
- Modbus scaling factor is calculated correctly
- unit conversion factors are calculated correctly
- all occurrences where a nullable specification object is accessed with an optional default value

## Changed

- requires `sgr-specification` 2.3


## [0.5.1] - 2026-04-28

## Changed

- updated minimal dependency versions, maintain Python 3.9 compatibility

### Fixed

- include `pyserial` in required dependencies, fixes error when serial device is created
- corrected Modbus byte/word order in order to match SGr specification


## [0.5.0] - 2025-10-27

### Added

- JSONata expressions as response query in REST / messaging data points and message filters
- XPath expressions as response query in REST / messaging data points and message filters

### Changed

- requires `sgr-specification` 2.2
- JSON values are returned as Python types, no longer converted to string


## [0.4.1] - 2025-10-20

### Fixed

- Ensured code compatibility with Python 3.9, as defined in project

### Changed

- removed `Protocol` as base class of CommHandler APIs, refactored class inheritance


## [0.4.0] - 2025-10-01

### Fixed

- validator is chosen according to data point type
- REST interface can return JSON as string

### Added

- implemented REST interface basic authentication
- implemented dynamic parameters in REST calls
- scaling of Modbus data point values
- implemented MQTT messaging interface
- implemented JMESpath mappings in response queries and message filters
- implemented regex in response queries and message filters

### Changed

- requires updated SGr specification `2.1.20250902`
- updated dependencies
- modified `subscribe()` method to provide reference to data point
- improved bearer authentication process


## [0.3.1] - 2025-04-16

### Fixed

- fixed syntax errors in write method of Modbus interface
- fixed Modbus data types in write method
- fixed configuration parameter substitution in EID content when certain characters are used

### Added

- implemented data point unit

## Changed

- data point "{{value}}" placeholders must be replaced with "\[\[value\]\]"
- implemented Modbus address offset


## [0.3.0] - 2025-04-01

### Fixed

- fixed configuration parameter substitution in EID content when certain characters are used

### Added

- Initial "usable" release
- implemented basic Modbus interface
- implemented basic REST interface
- implemented framework for generic, contact and messaging interfaces


## Note about Releases prior to 0.3.0

Releases prior to version 0.3.0 were created in a different package namespace
and were never meant to be used in production.
