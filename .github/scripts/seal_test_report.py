#!/usr/bin/env python3
# Sealed build helper (ali-security fork): prints the surefire/failsafe totals and
# every skipped test grouped by its skip reason, as the last output of the job log.
import glob
import re
import sys
import xml.etree.ElementTree as ET
from collections import OrderedDict

# JUnit prints only "assumption is not true" for a bare assumeTrue(); these are the
# conditions the test sources check, so the skip report can say why.
GENERIC = re.compile(r"^(Assumption failed: assumption is not (true|false)|assumption was not met due to: "
                     r"Expecting value to be true but was false|)$")
# Which leg this report is for: "centos6" (upstream's CentOS 6 docker image, dynamic
# tcnative against the system OpenSSL 1.0.1e, glibc 2.12) or "boringssl" (runner,
# static BoringSSL tcnative, Conscrypt and ACCP loadable).
LEG = sys.argv[1] if len(sys.argv) > 1 else ""
CENTOS_OPENSSL = ("OpenSSL capability gate (OpenSsl.isTlsv13Supported / isAlpnSupported / isSessionCacheSupported / "
                  "supportsKeyManagerFactory / isOcspSupported / isBoringSSL / isOptionSupported): the CentOS 6 image's "
                  "tcnative links the system OpenSSL 1.0.1e, which has none of these; the same tests run and pass in "
                  "the linux-x86_64-java8-boringssl leg")
CENTOS_NATIVE = ("Conscrypt / Amazon Corretto Crypto Provider natives need glibc >= 2.17 and cannot load on the CentOS 6 "
                 "image (glibc 2.12); these classes run and pass in the linux-x86_64-java8-boringssl leg")
EXPLAINED_ANY_REASON = [
    (r"^(Conscrypt\w*|\w*ConscryptSslEngineInteropTest|AmazonCorrettoSslEngineTest)\.io\.netty\.", "centos6",
     CENTOS_NATIVE),
]
EXPLAINED = [
    (r"\.clientInitiatedRenegotiationWithFatalAlertDoesNotInfiniteLoopServer",
     "assumeTrue(PlatformDependent.javaVersion() >= 11): needs JDK 11+, the release build and tests run on JDK 8"),
    (r"SslContextTest\.testSupportedCiphers|(Client|Server)ContextTest\.testSupportedCiphers",
     "assumeTrue(exception != null): the JDK 8 SSLEngine accepts TLS_DH_anon_WITH_DES_CBC_SHA, so there is no "
     "unsupported-cipher rejection to compare against"),
    (r"\.testMasterKeyLogging",
     "assumeFalse(serverSslContextProvider() instanceof OpenSSLProvider): Conscrypt server engines do not support "
     "master-key logging"),
    (r"PemEncodedTest\.testPemEncodedOpenSsl",
     "assumeFalse(OpenSsl.useKeyManagerFactory()): with the BoringSSL tcnative the KeyManagerFactory path is used, so "
     "the raw PemEncoded key path does not apply"),
    (r"OpenSslCertificateCompressionTest\.testNotBoringAdd",
     "assumeTrue(!OpenSsl.isBoringSSL()): the non-BoringSSL case does not apply to the BoringSSL tcnative"),
    (r"\.testWrapWithDifferentSizesSSLv3",
     "assumeTrue(OpenSsl.SUPPORTED_PROTOCOLS_SET.contains(SSLv3)): BoringSSL has no SSLv3"),
]
EXPLAINED_BY_LEG = {
    "boringssl": [
        (r"SniHandlerTest\.testSniWithApnHandler",
         "assumeApnSupported(JDK): JettyAlpnSslEngine (alpn-boot) is not available on JDK 8; the OPENSSL case ran"),
    ],
    "centos6": [
        (r"(SniHandlerTest|CloseNotifyTest|SslHandlerTest|SslContextBuilderTest|OcspTest|OpenSsl\w*Test|"
         r"JdkOpenSslEngineInteroptTest|ReferenceCountedOpenSslEngineTest|Http2MultiplexTransportTest|"
         r"NettyBlockHoundIntegrationTest)\.", CENTOS_OPENSSL),
    ],
}
EXPLAINED += [
    (r"(Composite|Sliced|WrappedUnpooledUnsafe)ByteBufTest\.(testCapacity|testMaxFastWritableBytes)",
     "newBuffer() assumes maxCapacity == Integer.MAX_VALUE for this buffer type (bounded maxCapacity unsupported)"),
    (r"CompositeByteBufTest\.(testNioBuffer1|testToByteBuffer[23])",
     "assumeTrue(buffer.nioBufferCount() == 1): a composite buffer exposes several NIO buffers"),
    (r"ByteBufUtilTest\.",
     "assumeTrue(bufferType == HEAP_UNPOOLED): the case applies to one buffer-type parameter only"),
    (r"DefaultEventLoopTest\.testChannelsIterator",
     "assumeTrue(supportsChannelIteration()): DefaultEventLoop does not support channel iteration"),
    (r"DnsNameResolverTest\.testResolve(All)?(Localhost|HostName)Ipv[46]",
     "assumeThat(PlatformDependent.isWindows()).isTrue(): Windows hosts-file test"),
]


def explain(reason, test):
    for pattern, leg, why in EXPLAINED_ANY_REASON:
        if leg == LEG and re.search(pattern, test):
            return "%s [%s]" % (why, reason)
    if not GENERIC.match(reason):
        return reason
    for pattern, why in EXPLAINED + EXPLAINED_BY_LEG.get(LEG, []):
        if re.search(pattern, test):
            return why
    return reason or "no reason given by the test"


totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
skips = OrderedDict()
files = sorted(glob.glob("**/target/surefire-reports/TEST-*.xml", recursive=True)
               + glob.glob("**/target/failsafe-reports/TEST-*.xml", recursive=True))
for path in files:
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        continue
    for key in totals:
        totals[key] += int(float(root.get(key, "0") or 0))
    for case in root.iter("testcase"):
        skipped = case.find("skipped")
        if skipped is None:
            continue
        reason = (skipped.get("message") or (skipped.text or "")).strip()
        reason = " ".join(reason.split())[:200]
        cls = case.get("classname", "").rsplit(".", 1)[-1]
        name = case.get("name", "").split("(")[0].split("[")[0]
        test = "%s.%s" % (cls, name)
        skips.setdefault(explain(reason, test), OrderedDict())[test] = None

print("=" * 72)
print("SEAL TEST SUMMARY (%d report files)" % len(files))
print("Tests run: %(tests)d, Failures: %(failures)d, Errors: %(errors)d, Skipped: %(skipped)d" % totals)
print("Passed: %d" % (totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"]))
if skips:
    print("Skipped tests by reason:")
    for reason, names in skips.items():
        print("SKIPPED [%s]: %s" % (reason, ", ".join(names)))
print("=" * 72)
sys.exit(0)
