-- Allow the full anime sticker library to be stored in news_comments.sticker.
-- Existing IDs range up to 39 characters; the previous 24-character cap rejected them.
alter table public.news_comments
  drop constraint if exists news_comments_body_or_attachment_check;

alter table public.news_comments
  add constraint news_comments_body_or_attachment_check
  check (
    length(coalesce(body, '')) <= 1200
    and (
      length(trim(coalesce(body, ''))) > 0
      or image_url is not null
      or video_url is not null
      or sticker is not null
    )
    and (image_url is null or length(image_url) <= 2048)
    and (video_url is null or length(video_url) <= 2048)
    and (sticker is null or length(sticker) <= 64)
  );
