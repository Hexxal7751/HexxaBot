-- HexxaBot V7 database upgrade
-- Run this once in Supabase SQL Editor using the project's service-role database owner.
-- This installs atomic stat/economy/job operations used by the V7 Python code.

CREATE OR REPLACE FUNCTION public.hexabot_apply_stat_delta(
    p_table_name text,
    p_user_id text,
    p_increments jsonb DEFAULT '{}'::jsonb,
    p_minima jsonb DEFAULT '{}'::jsonb,
    p_maxima jsonb DEFAULT '{}'::jsonb,
    p_sets jsonb DEFAULT '{}'::jsonb
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_key text;
    v_value jsonb;
    v_column_type text;
    v_sql_type text;
BEGIN
    IF p_table_name !~ '^(rps|guess_number|tictactoe|battle|flipnfind|kidnapped_jack|roulette)_stats_[0-9]+$' THEN
        RAISE EXCEPTION 'Invalid HexxaBot stats table name';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = p_table_name
    ) THEN
        RAISE EXCEPTION 'Stats table % does not exist. Run create_guild_tables first.', p_table_name;
    END IF;

    IF jsonb_typeof(COALESCE(p_increments, '{}'::jsonb)) <> 'object'
       OR jsonb_typeof(COALESCE(p_minima, '{}'::jsonb)) <> 'object'
       OR jsonb_typeof(COALESCE(p_maxima, '{}'::jsonb)) <> 'object'
       OR jsonb_typeof(COALESCE(p_sets, '{}'::jsonb)) <> 'object' THEN
        RAISE EXCEPTION 'Stat changes must be JSON objects';
    END IF;

    -- Create the row if necessary. ON CONFLICT serializes concurrent first writes
    -- against the primary key; the following UPDATE statements are all in this RPC transaction.
    EXECUTE format(
        'INSERT INTO public.%I (user_id) VALUES ($1) ON CONFLICT (user_id) DO NOTHING',
        p_table_name
    ) USING p_user_id;

    FOR v_key, v_value IN SELECT key, value FROM jsonb_each(COALESCE(p_increments, '{}'::jsonb)) LOOP
        SELECT data_type INTO v_column_type
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = p_table_name AND column_name = v_key;
        IF v_column_type IS NULL OR v_column_type NOT IN ('smallint', 'integer', 'bigint', 'numeric', 'real', 'double precision') THEN
            RAISE EXCEPTION 'Invalid numeric increment column: %', v_key;
        END IF;
        v_sql_type := CASE v_column_type
            WHEN 'smallint' THEN 'smallint'
            WHEN 'integer' THEN 'integer'
            WHEN 'bigint' THEN 'bigint'
            WHEN 'numeric' THEN 'numeric'
            WHEN 'real' THEN 'real'
            ELSE 'double precision'
        END;
        EXECUTE format(
            'UPDATE public.%I SET %I = COALESCE(%I, 0) + ($1::%s) WHERE user_id = $2',
            p_table_name, v_key, v_key, v_sql_type
        ) USING (v_value #>> '{}'), p_user_id;
    END LOOP;

    FOR v_key, v_value IN SELECT key, value FROM jsonb_each(COALESCE(p_minima, '{}'::jsonb)) LOOP
        SELECT data_type INTO v_column_type
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = p_table_name AND column_name = v_key;
        IF v_column_type IS NULL OR v_column_type NOT IN ('smallint', 'integer', 'bigint', 'numeric', 'real', 'double precision') THEN
            RAISE EXCEPTION 'Invalid numeric minimum column: %', v_key;
        END IF;
        v_sql_type := CASE v_column_type
            WHEN 'smallint' THEN 'smallint'
            WHEN 'integer' THEN 'integer'
            WHEN 'bigint' THEN 'bigint'
            WHEN 'numeric' THEN 'numeric'
            WHEN 'real' THEN 'real'
            ELSE 'double precision'
        END;
        EXECUTE format(
            'UPDATE public.%I SET %I = CASE WHEN %I IS NULL THEN ($1::%s) ELSE LEAST(%I, ($1::%s)) END WHERE user_id = $2',
            p_table_name, v_key, v_key, v_sql_type, v_key, v_sql_type
        ) USING (v_value #>> '{}'), p_user_id;
    END LOOP;

    FOR v_key, v_value IN SELECT key, value FROM jsonb_each(COALESCE(p_maxima, '{}'::jsonb)) LOOP
        SELECT data_type INTO v_column_type
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = p_table_name AND column_name = v_key;
        IF v_column_type IS NULL OR v_column_type NOT IN ('smallint', 'integer', 'bigint', 'numeric', 'real', 'double precision') THEN
            RAISE EXCEPTION 'Invalid numeric maximum column: %', v_key;
        END IF;
        v_sql_type := CASE v_column_type
            WHEN 'smallint' THEN 'smallint'
            WHEN 'integer' THEN 'integer'
            WHEN 'bigint' THEN 'bigint'
            WHEN 'numeric' THEN 'numeric'
            WHEN 'real' THEN 'real'
            ELSE 'double precision'
        END;
        EXECUTE format(
            'UPDATE public.%I SET %I = CASE WHEN %I IS NULL THEN ($1::%s) ELSE GREATEST(%I, ($1::%s)) END WHERE user_id = $2',
            p_table_name, v_key, v_key, v_sql_type, v_key, v_sql_type
        ) USING (v_value #>> '{}'), p_user_id;
    END LOOP;

    -- Only JSONB columns can be replaced through this path (Guess Number history).
    FOR v_key, v_value IN SELECT key, value FROM jsonb_each(COALESCE(p_sets, '{}'::jsonb)) LOOP
        SELECT data_type INTO v_column_type
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = p_table_name AND column_name = v_key;
        IF v_column_type IS DISTINCT FROM 'jsonb' THEN
            RAISE EXCEPTION 'Invalid JSONB replacement column: %', v_key;
        END IF;
        EXECUTE format('UPDATE public.%I SET %I = $1 WHERE user_id = $2', p_table_name, v_key)
            USING v_value, p_user_id;
    END LOOP;

    RETURN true;
END;
$$;

CREATE OR REPLACE FUNCTION public.hexabot_adjust_balance(p_user_id text, p_delta integer)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    IF p_user_id IS NULL OR p_user_id = '' THEN
        RAISE EXCEPTION 'p_user_id is required';
    END IF;

    INSERT INTO public.economy (user_id) VALUES (p_user_id)
    ON CONFLICT (user_id) DO NOTHING;

    UPDATE public.economy
    SET balance = COALESCE(balance, 0) + p_delta,
        total_earned = COALESCE(total_earned, 0) + GREATEST(p_delta, 0),
        total_spent = COALESCE(total_spent, 0) + GREATEST(-p_delta, 0),
        updated_at = now()
    WHERE user_id = p_user_id;

    RETURN true;
END;
$$;

CREATE OR REPLACE FUNCTION public.hexabot_claim_reward(p_user_id text, p_reward_type text)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_social public.social%ROWTYPE;
    v_now timestamptz := now();
    v_last_claim timestamptz;
    v_cooldown interval;
    v_base integer;
    v_current_streak integer;
    v_new_streak integer;
    v_reward integer;
    v_last_field text;
    v_streak_field text;
    v_total_field text;
    v_seconds_left integer;
BEGIN
    IF p_reward_type = 'daily' THEN
        v_cooldown := interval '1 day'; v_base := 100;
        v_last_field := 'last_daily'; v_streak_field := 'daily_streak'; v_total_field := 'total_daily_claimed';
    ELSIF p_reward_type = 'monthly' THEN
        v_cooldown := interval '30 days'; v_base := 3000;
        v_last_field := 'last_monthly'; v_streak_field := 'monthly_streak'; v_total_field := 'total_monthly_claimed';
    ELSIF p_reward_type = 'yearly' THEN
        v_cooldown := interval '365 days'; v_base := 36500;
        v_last_field := 'last_yearly'; v_streak_field := 'yearly_streak'; v_total_field := 'total_yearly_claimed';
    ELSE
        RETURN jsonb_build_object('success', false, 'reward', 0, 'streak', 0, 'error', 'Invalid reward type');
    END IF;

    INSERT INTO public.social (user_id) VALUES (p_user_id)
    ON CONFLICT (user_id) DO NOTHING;

    SELECT * INTO v_social FROM public.social WHERE user_id = p_user_id FOR UPDATE;
    v_last_claim := CASE p_reward_type
        WHEN 'daily' THEN v_social.last_daily
        WHEN 'monthly' THEN v_social.last_monthly
        ELSE v_social.last_yearly
    END;
    v_current_streak := CASE p_reward_type
        WHEN 'daily' THEN COALESCE(v_social.daily_streak, 0)
        WHEN 'monthly' THEN COALESCE(v_social.monthly_streak, 0)
        ELSE COALESCE(v_social.yearly_streak, 0)
    END;

    IF v_last_claim IS NOT NULL AND v_now < v_last_claim + v_cooldown THEN
        v_seconds_left := GREATEST(0, CEIL(EXTRACT(EPOCH FROM ((v_last_claim + v_cooldown) - v_now)))::integer);
        RETURN jsonb_build_object('success', false, 'reward', 0, 'streak', v_current_streak, 'seconds_left', v_seconds_left);
    END IF;

    v_new_streak := v_current_streak + 1;
    IF p_reward_type = 'daily' AND v_last_claim IS NOT NULL AND v_now - v_last_claim > interval '48 hours' THEN
        v_new_streak := 1;
    END IF;

    v_reward := (v_base * (1 + LEAST(v_current_streak * 0.1, 1.0)))::integer;

    UPDATE public.social
    SET last_daily = CASE WHEN p_reward_type = 'daily' THEN v_now ELSE last_daily END,
        last_monthly = CASE WHEN p_reward_type = 'monthly' THEN v_now ELSE last_monthly END,
        last_yearly = CASE WHEN p_reward_type = 'yearly' THEN v_now ELSE last_yearly END,
        daily_streak = CASE WHEN p_reward_type = 'daily' THEN v_new_streak ELSE daily_streak END,
        monthly_streak = CASE WHEN p_reward_type = 'monthly' THEN v_new_streak ELSE monthly_streak END,
        yearly_streak = CASE WHEN p_reward_type = 'yearly' THEN v_new_streak ELSE yearly_streak END,
        total_daily_claimed = COALESCE(total_daily_claimed, 0) + CASE WHEN p_reward_type = 'daily' THEN 1 ELSE 0 END,
        total_monthly_claimed = COALESCE(total_monthly_claimed, 0) + CASE WHEN p_reward_type = 'monthly' THEN 1 ELSE 0 END,
        total_yearly_claimed = COALESCE(total_yearly_claimed, 0) + CASE WHEN p_reward_type = 'yearly' THEN 1 ELSE 0 END,
        updated_at = v_now
    WHERE user_id = p_user_id;

    PERFORM public.hexabot_adjust_balance(p_user_id, v_reward);
    RETURN jsonb_build_object('success', true, 'reward', v_reward, 'streak', v_new_streak, 'seconds_left', 0);
END;
$$;

CREATE OR REPLACE FUNCTION public.hexabot_add_work_progress(p_user_id text, p_experience integer, p_earnings integer)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_rows integer;
BEGIN
    UPDATE public.jobs
    SET experience = COALESCE(experience, 0) + p_experience,
        last_work = now(),
        work_count = COALESCE(work_count, 0) + 1,
        total_earned = COALESCE(total_earned, 0) + p_earnings,
        grace_period_start = NULL,
        updated_at = now()
    WHERE user_id = p_user_id
      AND current_job IS NOT NULL;
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows = 0 THEN
        RETURN false;
    END IF;

    -- Job progress and its HXC payout commit or roll back together.
    IF NOT public.hexabot_adjust_balance(p_user_id, p_earnings) THEN
        RAISE EXCEPTION 'Could not apply work payout for user %', p_user_id;
    END IF;
    RETURN true;
END;
$$;

CREATE OR REPLACE FUNCTION public.hexabot_fire_user(p_user_id text, p_exp_penalty integer)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_rows integer;
BEGIN
    UPDATE public.jobs
    SET current_job = NULL,
        experience = GREATEST(0, COALESCE(experience, 0) - GREATEST(p_exp_penalty, 0)),
        work_count = 0,
        grace_period_start = NULL,
        updated_at = now()
    WHERE user_id = p_user_id
      AND current_job IS NOT NULL;
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    RETURN v_rows > 0;
END;
$$;

-- The bot authenticates with SUPABASE_KEY (service_role). Do not expose this key to the website.
REVOKE ALL ON FUNCTION public.hexabot_apply_stat_delta(text, text, jsonb, jsonb, jsonb, jsonb) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.hexabot_adjust_balance(text, integer) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.hexabot_claim_reward(text, text) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.hexabot_add_work_progress(text, integer, integer) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.hexabot_fire_user(text, integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.hexabot_apply_stat_delta(text, text, jsonb, jsonb, jsonb, jsonb) TO service_role;
GRANT EXECUTE ON FUNCTION public.hexabot_adjust_balance(text, integer) TO service_role;
GRANT EXECUTE ON FUNCTION public.hexabot_claim_reward(text, text) TO service_role;
GRANT EXECUTE ON FUNCTION public.hexabot_add_work_progress(text, integer, integer) TO service_role;
GRANT EXECUTE ON FUNCTION public.hexabot_fire_user(text, integer) TO service_role;

-- Check results with:
-- SELECT proname FROM pg_proc JOIN pg_namespace n ON n.oid = pg_proc.pronamespace
-- WHERE n.nspname = 'public' AND proname LIKE 'hexabot_%';
