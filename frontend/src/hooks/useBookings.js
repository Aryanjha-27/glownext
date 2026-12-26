import { useState, useEffect, useCallback } from "react";
import { listBookings } from "@/api/bookingApi";

export function useBookings(status = "All") {
  const [data, setData] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchBookings = useCallback(async () => {
    setIsLoading(true);
    try {
      const params = status && status !== "All" ? { status } : {};
      const res = await listBookings(params);
      setData(res);
    } catch (err) {
      setError(err);
    } finally {
      setIsLoading(false);
    }
  }, [status]);

  useEffect(() => {
    fetchBookings();
  }, [fetchBookings]);

  return { data, isLoading, error, refetch: fetchBookings };
}
