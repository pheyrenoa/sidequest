-- AI-assisted: Claude (claude.ai). Reviewed by Phey.
-- Photo storage. Files live under "<user id>/...". Public read so images load fast in the app;
-- paths use random UUIDs and only the owner can write or delete.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values
  ('quest-photos', 'quest-photos', true, 10485760, array['image/jpeg','image/png','image/webp','image/heic']),
  ('log-photos', 'log-photos', true, 10485760, array['image/jpeg','image/png','image/webp','image/heic']),
  ('avatars', 'avatars', true, 5242880, array['image/jpeg','image/png','image/webp'])
on conflict (id) do nothing;

create policy "photos: owner can upload" on storage.objects for insert to authenticated
  with check (bucket_id in ('quest-photos','log-photos','avatars') and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "photos: owner can update" on storage.objects for update to authenticated
  using (bucket_id in ('quest-photos','log-photos','avatars') and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "photos: owner can delete" on storage.objects for delete to authenticated
  using (bucket_id in ('quest-photos','log-photos','avatars') and (storage.foldername(name))[1] = (select auth.uid())::text);
