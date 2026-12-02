# ================= SESSION ALERTS =================

def check_session_alerts(state):

    now_utc = datetime.now(UTC)

    for session in SESSIONS:

        local_tz = ZoneInfo(session["timezone"])

        local_now = now_utc.astimezone(local_tz)

        opening = local_now.replace(
            hour=session["open_hour"],
            minute=session["open_minute"],
            second=0,
            microsecond=0
        )

        alert_time = opening - timedelta(minutes=30)

        opening_utc = opening.astimezone(UTC)
        alert_utc = alert_time.astimezone(UTC)

        # ارسال هشدار در هر زمان بین 30 دقیقه
        # قبل از شروع تا لحظه شروع سشن
        if not (alert_utc <= now_utc < opening_utc):
            continue

        alert_key = (
            f"{session['name']}_"
            f"{local_now.date().isoformat()}"
        )

        if state["session_alerts"].get(alert_key):
            continue

        image_file = create_session_clock(now_utc)

        caption = (
            f"⏰ {session['name']} SESSION STARTS IN 30 MINUTES\n\n"
            f"Opening Time: {opening.strftime('%H:%M')}\n"
            f"Timezone: {session['timezone']}\n"
            f"Current Local Time: {local_now.strftime('%H:%M')}\n\n"
            f"FOREX MARKET SESSIONS"
        )

        send_photo(image_file, caption)

        state["session_alerts"][alert_key] = True

        save_state(state)

        print(
            "SESSION ALERT SENT:",
            session["name"],
            alert_key
        )
