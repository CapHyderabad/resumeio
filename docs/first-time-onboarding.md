# First-Time Onboarding Guide

Follow these five steps to get started in under five minutes:

1. **Create your private workspace:**
   ```bash
   resumeio init-workspace
   ```
   Your personal files live safely at `~/.resumeio/workspace` (`0o700`), completely outside any cloned code repository.

2. **Start your profile (partial is fine):**
   ```bash
   resumeio init-profile \
     --full-name "Jordan Taylor" \
     --email "jordan.taylor@example.com" \
     --profession "Software Engineering" \
     --target-roles "Backend Engineer,Software Developer" \
     --work-modes "remote,hybrid"
   ```

3. **Import an existing resume or LinkedIn export (optional):**
   ```bash
   resumeio ingest ~/Documents/my_resume.pdf
   resumeio staging-report <batch_id>
   ```
   Review extracted facts, resolve any conflicting dates, and approve verified entries (`resumeio approve <batch_id> <pending_id>`).

4. **Check your profile status:**
   ```bash
   resumeio status
   ```
   Resumeio shows what is verified and which sections are still missing—you can evaluate jobs even while your profile is partial.

5. **Evaluate your first job description:**
   ```bash
   resumeio apply --slug target-role --file ~/Downloads/job.txt
   resumeio show-assessment --slug target-role
   ```
