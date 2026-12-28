import { QueryClientProvider } from '@tanstack/react-query'
import { useState } from 'react'
import { RouterProvider, type createMemoryRouter } from 'react-router'
import { createQueryClient } from './api/queries'

export function App({ router }: { router: ReturnType<typeof createMemoryRouter> }) {
  const [client] = useState(createQueryClient)
  return <QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>
}
