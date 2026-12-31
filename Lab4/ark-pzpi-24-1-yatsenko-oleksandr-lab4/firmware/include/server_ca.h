#pragma once
// Root certificate of the server in PEM format. HTTPS does not work without it.
// To embed your own: python tools/embed_ca.py ../root.crt
static const char kServerCa[] = R"PEM(
REPLACE_WITH_ROOT_CERTIFICATE
)PEM";
