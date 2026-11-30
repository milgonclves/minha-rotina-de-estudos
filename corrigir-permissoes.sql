-- Execute no SQL Editor do Supabase para habilitar gravação de anotações e atividades.
grant usage on schema public to authenticated;
grant select, insert, update, delete on public.study_days to authenticated;
grant select, insert, update, delete on public.study_activities to authenticated;
