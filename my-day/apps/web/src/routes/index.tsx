import { createFileRoute } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { dayApproveItem, dayCurrent, dayRefresh, dayRejectItem } from "@/api/generated";
import type { DayItem, DayPlanResponse } from "@/api/generated/types.gen";

const formatTime = (value: string | null | undefined) => {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("he-IL", { dateStyle: "medium", timeStyle: "short" }).format(date);
};

const errorText = (error: unknown) => (error instanceof Error ? error.message : "משהו השתבש");

const Home = () => {
  const queryClient = useQueryClient();
  const planQuery = useQuery({
    queryKey: ["day-plan"],
    queryFn: async () => {
      const response = await dayCurrent();
      if (response.error) throw new Error("לא ניתן לטעון את תוכנית היום");
      return response.data as DayPlanResponse;
    },
  });
  const refresh = useMutation({
    mutationFn: async () => {
      const response = await dayRefresh({
        body: { time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone },
      });
      if (response.error) throw new Error("רענון היום נכשל");
      return response.data as DayPlanResponse;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["day-plan"] }),
  });
  const approve = useMutation({
    mutationFn: async (item: DayItem) => {
      const response = await dayApproveItem({ path: { item_id: item.id } });
      if (response.error) throw new Error("הוספת האירוע ליומן נכשלה");
      return response.data as DayPlanResponse;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["day-plan"] }),
  });
  const reject = useMutation({
    mutationFn: async (item: DayItem) => {
      const response = await dayRejectItem({ path: { item_id: item.id } });
      if (response.error) throw new Error("דחיית הפריט נכשלה");
      return response.data as DayPlanResponse;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["day-plan"] }),
  });
  const plan = planQuery.data;
  const mutationError = refresh.error ?? approve.error ?? reject.error;

  return (
    <main dir="rtl" lang="he" className="mx-auto flex min-h-full max-w-4xl flex-col gap-6 p-6">
      <header className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold">ניהול היום</h1>
          <p className="text-sm text-gray-500">Gmail ו־Google Calendar, עם אישור לפני כל שינוי</p>
        </div>
        <button
          type="button"
          onClick={() => refresh.mutate()}
          disabled={refresh.isPending}
          className="rounded-lg bg-blue-600 px-4 py-2 text-white disabled:opacity-50"
        >
          {refresh.isPending ? "מרענן..." : "רענן את היום"}
        </button>
      </header>

      {mutationError ? <p className="rounded-lg bg-red-50 p-3 text-red-700">{errorText(mutationError)}</p> : null}
      {planQuery.error ? <p className="rounded-lg bg-red-50 p-3 text-red-700">{errorText(planQuery.error)}</p> : null}

      {plan?.summary ? <section className="rounded-xl bg-blue-50 p-4">{plan.summary}</section> : null}

      <section className="flex flex-col gap-3">
        {plan?.items?.length ? (
          plan.items.map((item) => (
            <article key={item.id} className="rounded-xl border p-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-lg font-medium">{item.title}</h2>
                  {item.details ? <p className="mt-1 text-sm text-gray-600">{item.details}</p> : null}
                  {item.start_time ? <p className="mt-2 text-sm">{formatTime(item.start_time)}</p> : null}
                </div>
                <span className="rounded-full bg-gray-100 px-3 py-1 text-xs">{item.status}</span>
              </div>
              {item.action === "create_event" && item.status === "pending" ? (
                <div className="mt-4 flex gap-2">
                  <button
                    type="button"
                    onClick={() => approve.mutate(item)}
                    disabled={approve.isPending}
                    className="rounded-lg bg-green-600 px-3 py-2 text-white disabled:opacity-50"
                  >
                    הוסף ליומן
                  </button>
                  <button
                    type="button"
                    onClick={() => reject.mutate(item)}
                    disabled={reject.isPending}
                    className="rounded-lg border px-3 py-2 disabled:opacity-50"
                  >
                    דחה
                  </button>
                </div>
              ) : null}
            </article>
          ))
        ) : (
          <p className="text-gray-500">אין פריטים עדיין. לחץ על “רענן את היום” כדי לטעון פגישות ומשימות.</p>
        )}
      </section>
    </main>
  );
};

export const Route = createFileRoute("/")({
  component: Home,
});
