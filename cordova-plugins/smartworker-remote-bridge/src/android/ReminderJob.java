package com.smartworker.bridge;

import android.app.job.JobParameters;
import android.app.job.JobService;

/** Run by Android when there is a network again and entries are still here. */
public class ReminderJob extends JobService {
    @Override
    public boolean onStartJob(JobParameters params) {
        Reminders.internetIsBack(getApplicationContext());
        return false;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return true;
    }
}
