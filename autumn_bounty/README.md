# Autumn’s Bounty

Ida’s Cupcake Cafe workbook for sales, special orders, and the daily bake board.

## Local preview

From the repository root with Python 3.11 or later:

```powershell
uv run --no-project python -m autumn_bounty
```

Open [the device preview](http://127.0.0.1:8765/preview) for live phone and tablet frames, or [the full app](http://127.0.0.1:8765/). Select **Try staff** or **Try Autumn** to explore either role. Frames share the same remembered sign-in. Refresh the other frame after switching roles or making an entry.

The preview only listens on the local computer. Its sample data and session key are saved in the ignored `autumn_bounty/instance/` directory. Run `python -m autumn_bounty --port 8766` if the default port is in use.

## Daily workflow

1. In **Admin → Flavors & par**, edit target stock and cupcakes per full batch in the grid. Uncheck **Active** to archive a flavor. Previous entries and existing orders stay in the workbook.
2. Staff use **Orders** to record cakes and other custom orders. Cupcake orders come from existing stock by default. Log those cupcakes in **Sales** when they are picked up. For a large cupcake order, select **Bake separately for a large order** and set its bake day. Cakes appear in their own board column. Assign a flavor when known. Other custom items appear below the board.
3. In **Admin → Daily counts**, enter actual opening stock when it differs from the stock target. Under **Orders**, enter extra cupcakes to bake for orders recorded outside the app. Stock at target is green, below target is yellow, and any size at or below half its configured target turns the flavor red. **Restock batches** defaults to what’s needed after sales. Edit that number for the selected day, or clear an override to return to Auto. Daily counts save automatically after a brief pause.
4. The bake board shows the shortfall after sales plus cupcake orders scheduled for the bake day. An override replaces the restock portion of the batch total. An explicit zero skips restock for that flavor and still includes its orders. Cupcake quantities of zero appear as dashes. Flavors with no work disappear. The board rounds up to the next half batch. A missing yield leaves the automatic batch count open.
5. Use **Print board** to print on US Letter. The browser’s print dialog supports paper printing or saving a PDF.

Dates and log times use Oregon’s Pacific time. Staff enter their own names with the shared password. **History** shows sales and orders with filters by employee and action. Autumn can void entries, which remain visible with a Voided status. Remembered sign-ins expire after 90 days.

## AWS deployment

The production URL is `https://idas.bstroh.com`. The bakery CDK app manages its API Gateway domain, Lambda, and DynamoDB table with point-in-time recovery.

The **Deploy Autumn's Bounty** GitHub Actions workflow uses the repository's `AWS_ROLE_ARN` to deploy on changes merged to `main`. It generates the login secret on the first run if it does not exist. Retrieve `staff_password` and `admin_password` from `autumn-bounty/login` in AWS Secrets Manager in `us-east-1`. Keep `session_key` private.

For manual deployment:

1. Set up a Secrets Manager secret named `autumn-bounty/login` in `us-east-1`. Use JSON keys `staff_password`, `admin_password`, and `session_key`. Use separate passwords of at least 8 characters and a random session key of at least 32 characters. The stack uses the default AWS-managed Secrets Manager key.
2. Use the repository’s configured AWS account and CDK CLI. Review the diff, then deploy the named stack when ready:

   ```powershell
   uv run cdk --app "uv run python -m autumn_bounty.infra" diff AutumnBounty
   uv run cdk --app "uv run python -m autumn_bounty.infra" deploy AutumnBounty
   ```

3. Sign in as Autumn and enter Ida’s actual par levels. Par starts at zero. Full-batch yields default to 144 minis, 72 kids, and 36 gourmet and can be edited per flavor. The demo data and demo sign-ins are local-only.

Autumn can update either password in **Admin → Update passwords** by confirming her current admin password. The app reads the current Secrets Manager version per request. An update signs out existing sessions and keeps the session that saved the update signed in.
