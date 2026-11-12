import { Droplets, ShieldCheck, Sprout, Waves } from "lucide-react";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <aside className="hidden flex-col justify-between bg-brand-800 p-10 text-white lg:flex">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <span className="rounded-lg bg-white/15 p-1.5"><Sprout className="h-5 w-5" /></span> Smart Irrigation
        </div>
        <div>
          <h1 className="max-w-md text-3xl font-semibold leading-tight">Water every zone exactly as much as the crop needs.</h1>
          <ul className="mt-8 space-y-4 text-sm text-brand-100">
            <li className="flex gap-3"><Droplets className="mt-0.5 h-5 w-5 shrink-0" /> Live soil, weather and tank data from ESP32 controllers in the field.</li>
            <li className="flex gap-3"><Waves className="mt-0.5 h-5 w-5 shrink-0" /> ML water prediction checked against an FAO-56 evapotranspiration baseline.</li>
            <li className="flex gap-3"><ShieldCheck className="mt-0.5 h-5 w-5 shrink-0" /> Every pump command passes safety checks in the cloud and again on the controller.</li>
          </ul>
        </div>
        <p className="text-xs text-brand-200">Smart Irrigation with ML-Based Water Prediction · IoT · AI · Cloud</p>
      </aside>
      <main className="flex items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-md">
          <div className="mb-8 flex items-center gap-2 text-sm font-semibold lg:hidden">
            <span className="rounded-lg bg-brand-600 p-1.5 text-white"><Sprout className="h-5 w-5" /></span> Smart Irrigation
          </div>
          {children}
        </div>
      </main>
    </div>
  );
}
