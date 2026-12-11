/** @type {import('next').NextConfig} */
const nextConfig = {
  // Exportación estática (web/out) para publicarla en Cloudflare Pages.
  // La API se consume desde el navegador vía NEXT_PUBLIC_API_URL.
  output: "export",
  images: { unoptimized: true },
  trailingSlash: true,
};

export default nextConfig;
