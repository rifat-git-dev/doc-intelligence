import type { NextConfig } from "next";

// Who may show the app in a frame. Default: this site only. A host that embeds the app in its own page
// (a Hugging Face Space) sets FRAME_ANCESTORS at build time, e.g. "'self' https://huggingface.co".
const frameAncestors = process.env.FRAME_ANCESTORS || "'self'";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  // X-Frame-Options cannot name another site, so it is only sent when framing is same-site only.
  ...(process.env.FRAME_ANCESTORS ? [] : [{ key: "X-Frame-Options", value: "SAMEORIGIN" }]),
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" },
  {
    key: "Content-Security-Policy",
    value: [
      "default-src 'self'",
      // Next.js injects inline bootstrap scripts; 'unsafe-eval' is only needed by the dev server
      `script-src 'self' 'unsafe-inline'${process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : ""}`,
      "style-src 'self' 'unsafe-inline'",
      "img-src 'self' data: blob:",
      "font-src 'self'",
      "connect-src 'self'",
      "frame-src 'self'",
      "object-src 'self'",
      `frame-ancestors ${frameAncestors}`,
      "base-uri 'self'",
      "form-action 'self'",
    ].join("; "),
  },
];

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  output: "standalone",
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async headers() {
    return [
      // Pages get the strict policy; the API proxy forwards the backend's own headers.
      { source: "/((?!api/).*)", headers: securityHeaders },
    ];
  },
};

export default nextConfig;
