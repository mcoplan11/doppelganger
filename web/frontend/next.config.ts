import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Send www.doppelgangerlabs.com to the apex domain so Google consolidates
  // signals on one host (Search Console was indexing both).
  async redirects() {
    return [
      {
        source: "/:path*",
        has: [{ type: "host", value: "www.doppelgangerlabs.com" }],
        destination: "https://doppelgangerlabs.com/:path*",
        permanent: true,
      },
    ];
  },
};

export default nextConfig;
