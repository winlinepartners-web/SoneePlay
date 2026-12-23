-- News discussion moderation: block abusive language, targeted insults, slurs, and threats.
create or replace function public.news_comment_text_allowed(p_text text)
returns boolean
language plpgsql
immutable
set search_path = pg_catalog
as $$
declare
  v text := lower(coalesce(p_text, ''));
  compact text;
begin
  v := translate(v, 'ё', 'е');
  v := regexp_replace(v, '[\u200B-\u200D\uFEFF]', '', 'g');
  v := regexp_replace(v, '(.)\1{2,}', '\1\1', 'g');
  compact := regexp_replace(v, '[^[:alnum:]]', '', 'g');

  if v ~ '(^|[^[:alnum:]])(сука|бля[дт]?|пизд[а-я]*|хуй[а-я]*|ху[йеёя][а-я]*|еб[а-я]*|муд[а-я]*|долбо[её]б[а-я]*|дебил[а-я]*|идиот[а-я]*|дурак[а-я]*|туп[а-я]*|урод[а-я]*|твар[а-я]*|мраз[а-я]*|ублюд[а-я]*|сволоч[а-я]*|скотин[а-я]*|гнид[а-я]*|падл[а-я]*|ничтож[а-я]*|чмо|лох|козел|гандон[а-я]*|пидор[а-я]*|fuck[[:alpha:]]*|shit[[:alpha:]]*|bitch[[:alpha:]]*|asshole[[:alpha:]]*|bastard[[:alpha:]]*|retard[[:alpha:]]*|moron|stupid|loser|dumbass)([^[:alnum:]]|$)' then
    return false;
  end if;

  if compact ~ '(долбо[её]б|пошелнахуй|пошланахуй|идиот|дебил|дурак|тупой|тупая|тупые|мразь|ублюд|сволоч|скотин|гнид|падл|ничтож|уебок|пиздец|fuckyou|killyourself|kys|сдохни|убейсебя|ятебяубью|suka|blyad|blyat|nahui|nahuy|mudak|pidor|dumbass)' then
    return false;
  end if;

  if v ~ '(^|[^[:alnum:]])(kys|kill[[:space:]]+yourself|убей[[:space:]]+себя|сдохни|умри|я[[:space:]]+тебя[[:space:]]+убью|найду[[:space:]]+и[[:space:]]+убью)([^[:alnum:]]|$)' then
    return false;
  end if;
  return true;
end;
$$;

create or replace function public.reject_harassing_news_comment()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
begin
  if not public.news_comment_text_allowed(new.body) then
    raise exception 'Сообщение содержит оскорбления, ненормативную лексику или угрозы. Переформулируй его уважительно.'
      using errcode = '22023';
  end if;
  return new;
end;
$$;

drop trigger if exists news_comments_moderation_guard on public.news_comments;
create trigger news_comments_moderation_guard
before insert or update of body on public.news_comments
for each row
execute function public.reject_harassing_news_comment();

grant execute on function public.news_comment_text_allowed(text) to anon, authenticated;
