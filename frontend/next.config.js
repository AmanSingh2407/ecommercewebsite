
/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,

  // Django routes require the trailing slash, so keep it when proxying to the backend.
  skipTrailingSlashRedirect: true,

  async rewrites() {
    return [
      {
        source: "/api/:path*/",
        destination: "http://localhost:8000/api/:path*/",
      },
      {
        source: "/api/:path*",
        destination: "http://localhost:8000/api/:path*",
      },
      {
        source: "/media/:path*",
        destination: "http://localhost:8000/media/:path*",
      },
    ];
  },
};

module.exports = nextConfig;
