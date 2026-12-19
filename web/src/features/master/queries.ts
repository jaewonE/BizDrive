import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from '../../api/client'

export type Project = Schemas['Project']
export type ExpenseCategory = Schemas['ExpenseCategory']

export const searchProjects = (q?: string, signal?: AbortSignal) => {
  const trimmed = q?.trim()
  return unwrap(api.GET('/v1/projects', { params: { query: trimmed ? { q: trimmed } : {} }, signal }))
}

export const useExpenseCategories = () =>
  useQuery({
    queryKey: ['expense-categories'],
    queryFn: () => unwrap(api.GET('/v1/expense-categories', {})),
    staleTime: 300_000,
  })
