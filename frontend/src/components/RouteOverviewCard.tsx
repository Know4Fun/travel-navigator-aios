import React, { useEffect, useRef } from 'react';
import L from 'leaflet';
import { Expand, MapPin, Train } from 'lucide-react';
import { Itinerary, RouteWaypoint } from '../types/travel';

interface RouteOverviewCardProps {
  itinerary: Itinerary;
  onExpandMap: () => void;
  onOpenDocument: () => void;
  onFocusWaypoint: (wp: RouteWaypoint) => void;
}

export const RouteOverviewCard: React.FC<RouteOverviewCardProps> = ({
  itinerary,
  onExpandMap,
  onOpenDocument,
  onFocusWaypoint,
}) => {
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const waypoints = itinerary.solved_plan.waypoints;

  useEffect(() => {
    if (!mapContainerRef.current) return;

    if (mapRef.current) {
      mapRef.current.remove();
      mapRef.current = null;
    }

    const map = L.map(mapContainerRef.current, {
      zoomControl: true,
      attributionControl: false,
      scrollWheelZoom: false,
    });
    mapRef.current = map;

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18,
    }).addTo(map);

    const pts: L.LatLngTuple[] = waypoints.map((w) => [w.lat, w.lng]);
    if (pts.length > 0) {
      L.polyline(pts, {
        color: '#1F3B2C',
        weight: 3,
        dashArray: '6 5',
        opacity: 0.85,
      }).addTo(map);

      waypoints.forEach((wp) => {
        const cls =
          wp.category === 'stay'
            ? 'tn-pin tn-pin-stay'
            : wp.category === 'dining'
              ? 'tn-pin tn-pin-dining'
              : 'tn-pin';
        const icon = L.divIcon({
          className: '',
          html: `<div class="${cls}">${wp.order}</div>`,
          iconSize: [26, 26],
          iconAnchor: [13, 13],
        });
        L.marker([wp.lat, wp.lng], { icon })
          .bindPopup(`<b>${wp.name}</b><br/>Day ${wp.day_index} · ${wp.time_range}`)
          .addTo(map);
      });

      const bounds = L.latLngBounds(pts);
      map.fitBounds(bounds, { padding: [26, 26], maxZoom: 12 });
    } else {
      map.setView([39.9042, 116.4074], 5);
    }

    setTimeout(() => map.invalidateSize(), 120);

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [waypoints]);

  return (
    <div className="bg-white rounded-2xl border border-linen-200 shadow-sm p-5 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[12px] font-medium text-forest-700 mb-0.5">路线概览</div>
          <div className="text-[14.5px] font-semibold text-stone-900">
            {itinerary.city_route_summary}
          </div>
        </div>
        <button
          onClick={onExpandMap}
          title="在右侧大屏展开互动地图"
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-linen-50 hover:bg-linen-100 border border-linen-200 text-[12px] text-stone-700 transition-colors"
        >
          <Expand className="w-3.5 h-3.5" />
          <span>放大地图</span>
        </button>
      </div>

      {/* Embedded Leaflet Map (inspired by 小红书 问点点) */}
      <div className="relative rounded-xl overflow-hidden border border-linen-200 h-[210px] bg-linen-100">
        <div ref={mapContainerRef} className="w-full h-full z-0" />
      </div>

      {/* Vertical Day Timeline (inspired by 问点点) */}
      <div className="space-y-4 pt-1">
        {itinerary.solved_plan.days.map((day) => {
          const transitSlot = day.slots.find((s) => s.activity_type === '跨城交通');
          const dayWaypoints = waypoints.filter(
            (w) => w.day_index === day.day_index && w.category !== 'origin'
          );
          return (
            <div key={day.day_index} className="relative pl-4 border-l-2 border-linen-200 space-y-1.5">
              <div className="w-2 h-2 rounded-full bg-forest-700 absolute -left-[5px] top-1.5" />
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11.5px] font-medium text-stone-400">
                  Day {day.day_index} · {day.date_label} · {day.city}
                </span>
                <span className="text-[11px] text-stone-400">
                  优化动线 {day.route_distance_km.toFixed(1)} km
                </span>
              </div>
              <div className="text-[13.5px] font-semibold text-stone-900">{day.theme}</div>
              {transitSlot && (
                <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-linen-50 border border-linen-200 text-[12px] text-stone-700">
                  <Train className="w-3.5 h-3.5 text-forest-700" />
                  <span>{transitSlot.title}</span>
                </div>
              )}
              <div className="flex flex-wrap gap-1.5 pt-0.5">
                {dayWaypoints.map((wp) => (
                  <button
                    key={`${wp.order}-${wp.name}`}
                    onClick={() => onFocusWaypoint(wp)}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-forest-50 hover:bg-forest-100 text-forest-800 text-[12px] font-medium transition-colors"
                  >
                    <MapPin className="w-3 h-3" />
                    <span>{wp.name}</span>
                  </button>
                ))}
              </div>
            </div>
          );
        })}
      </div>

      <div className="pt-2 border-t border-linen-100 flex items-center justify-between text-[12px]">
        <span className="text-stone-500">
          预算总计 ¥{itinerary.solved_plan.budget_ledger.estimated_total_cny.toFixed(0)} / ¥
          {itinerary.solved_plan.budget_ledger.total_budget_cny.toFixed(0)}
        </span>
        <button
          onClick={onOpenDocument}
          className="text-forest-700 hover:text-forest-800 font-medium"
        >
          查看完整每日行程表 →
        </button>
      </div>
    </div>
  );
};
