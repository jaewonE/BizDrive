import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from '../../api/client'

export type Trip = Schemas['Trip']
export type TripDetail = Schemas['TripDetail']
export type Photo = Schemas['Photo']
export type TripFilters = {
  vehicle_kind?: Schemas['VehicleKind']
  vehicle_id?: string
  employee_id?: string
  from?: string
  to?: string
  status?: Schemas['TripStatus']
  review_status?: Schemas['ReviewStatus']
  sort?: 'needs_attention' | 'newest'
  page?: number
  page_size?: number
}

export const listTrips = (query: TripFilters) => unwrap(api.GET('/v1/trips', { params: { query } }))
export const getTrip = (id: string) => unwrap(api.GET('/v1/trips/{trip_id}', { params: { path: { trip_id: id } } }))

export const useTrips = (query: TripFilters) => useQuery({ queryKey: ['trips', query], queryFn: () => listTrips(query), placeholderData: (previous) => previous })

export const useVehicles = (kind?: Schemas['VehicleKind']) =>
  useQuery({ queryKey: ['vehicles', kind ?? 'all'], queryFn: () => unwrap(api.GET('/v1/vehicles', { params: { query: { kind } } })), staleTime: 60_000 })

export const useEmployees = () =>
  useQuery({ queryKey: ['employees'], queryFn: () => unwrap(api.GET('/v1/employees', {})), staleTime: 300_000 })

export const useProjects = () =>
  useQuery({ queryKey: ['projects'], queryFn: () => unwrap(api.GET('/v1/projects', {})), staleTime: 300_000 })

export const currentPhoto = (trip: TripDetail, phase: Schemas['Phase']) => trip.photos.find((photo) => photo.phase === phase && photo.is_current) ?? null
export const isAnalyzing = (photo: Photo | null) => photo != null && ['AWAITING_UPLOAD', 'QUEUED', 'ANALYZING'].includes(photo.analysis_status)
