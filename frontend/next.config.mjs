/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // The Docker image (frontend/Dockerfile) sets NEXT_OUTPUT=standalone to get a self-contained
  // server. Without it `npm run build && npm start` runs the regular Next.js server.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  poweredByHeader: false,
};

export default nextConfig;
