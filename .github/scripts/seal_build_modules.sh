#!/bin/bash
# ----------------------------------------------------------------------------
# Sealed build helper (ali-security fork). Runs upstream's `build` service command
# (./mvnw -B -ntp clean install -Dio.netty.testsuite.badHost=netty.io
#  -Dtcnative.classifier=linux-x86_64-fedora, then the testsuite-shading
# integration tests) split across matrix legs, so each leg fits the fork's CI time
# budget while the legs together run every module's tests.
#
#   $1  comma-separated module list whose tests this leg runs
#   $2  optional test selector (space-separated test class names); when set only the
#       primary leg runs, and only the selected tests
#   $3  "true" on the primary leg (the one whose jars are uploaded)
#   $4  optional tcnative selection; defaults to the `build` service's
#       -Dtcnative.classifier=linux-x86_64-fedora (use -Pboringssl for the static
#       BoringSSL tcnative, as upstream's build-boringssl-static service does)
# ----------------------------------------------------------------------------
set -e

MODULES="$1"
TEST_FILTER="$2"
PRIMARY="$3"
TCNATIVE="${4:--Dtcnative.classifier=linux-x86_64-fedora}"

COMMON="-Dio.netty.testsuite.badHost=netty.io $TCNATIVE"
# Style / API-compat / signature gates: they never execute code, so they are off.
GATES="-Dcheckstyle.skip=true -Drevapi.skip=true -Dforbiddenapis.skip=true -Danimal.sniffer.skip=true"

if [ -n "$TEST_FILTER" ] && [ "$PRIMARY" != "true" ]; then
    echo "test-filter '$TEST_FILTER' set: scoped tests run on the primary leg only"
    exit 0
fi

# Build and install every module (tests compiled, not run) so each leg resolves
# the reactor's own artifacts.
./mvnw -B -ntp clean install -DskipTests=true $COMMON $GATES

if [ -n "$TEST_FILTER" ]; then
    TESTS=$(echo "$TEST_FILTER" | tr ' ' ',')
    ./mvnw -B -ntp test -Dtest="$TESTS" -Dsurefire.failIfNoSpecifiedTests=false $COMMON $GATES
    exit 0
fi

./mvnw -B -ntp install -pl "$MODULES" $COMMON $GATES

if [[ ",$MODULES," == *",testsuite-shading,"* ]]; then
    cd testsuite-shading
    ../mvnw -B -ntp integration-test failsafe:verify $COMMON $GATES
fi
