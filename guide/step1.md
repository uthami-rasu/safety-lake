# Step 1: first Terraform resource (detailed, with code)

**Goal:** learn the Terraform loop (write → init → plan → apply → destroy) by creating one S3 bucket in LocalStack.
**Time:** about 1 hour. **Tested:** this exact code works against your LocalStack (provider `hashicorp/aws` 6.75.0, 09/12/2026).

## Where you are on the map

You start with **Terraform**, the tool that builds everything else. The practice bucket you make here isn't on the map, because it's only for learning.

![Architecture diagram with red boxes round Terraform](images/step1.png)

**Type the code yourself** rather than copy-pasting: typing it is how the syntax sticks. Read the "why" under each file.

---

## 1.0 Before you start

```bash
# in the project root (the safety-lake folder)
bash guide/prereqs.sh     # every line must say OK
mkdir -p infra
```

> **In one sentence:** Check that all the tools are ready, then make a folder for the Terraform files.

---

## 1.1 The five files

Terraform reads **every `.tf` file in the folder** as one configuration. Splitting into files is only for humans:
the names below are the convention most teams use.

```
infra/
├── versions.tf     which Terraform + which provider versions
├── providers.tf    how to talk to AWS (region, default tags)
├── variables.tf    inputs (names you can change without editing code)
├── main.tf         the actual resources
└── outputs.tf      values Terraform prints / other tools read
```

### `infra/versions.tf`

```hcl
terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}
```

> **In one sentence:** Use a recent Terraform, and download the official AWS plugin, any version 6.

Why:
- `required_version` stops someone with an old Terraform from running this and getting strange errors.
- `source = "hashicorp/aws"` is the official AWS provider (the plugin that knows every AWS API).
- `version = "~> 6.0"` means "6.anything, never 7.0": you get bug fixes, but not a major version that may break your code.

### `infra/providers.tf`

```hcl
provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      project     = var.project_name
      environment = var.environment
      managed_by  = "terraform"
    }
  }
}
```

> **In one sentence:** Work in one AWS region, and put the same three name tags on everything we create.

Why:
- `region` comes from a variable, so the same code can deploy anywhere.
- `default_tags` puts these tags on **every** resource this provider creates. In real AWS, tags are how a company
  answers "who owns this, and what does it cost?". Setting them once here means you can never forget them.
- There is **no LocalStack address here**. `tflocal` adds it at run time. That is why the same code later deploys to
  real AWS with plain `terraform` (step 11).

### `infra/variables.tf`

```hcl
variable "project_name" {
  description = "Short name used as a prefix for every resource."
  type        = string
  default     = "safety-lake"
}

variable "environment" {
  description = "Where this runs: local (LocalStack) or aws."
  type        = string
  default     = "local"
}

variable "aws_region" {
  description = "AWS region for every resource."
  type        = string
  default     = "us-east-1"
}
```

> **In one sentence:** Three settings (project name, environment, region) that we can change in one place instead of everywhere.

Why:
- A variable is an input. `var.project_name` reads it anywhere in the folder.
- `type` makes Terraform reject wrong input (for example a number where text is expected).
- `default` is used when you don't pass a value. To override one without editing the file:
  `tflocal plan -var="environment=dev"`.

### `infra/main.tf`

```hcl
resource "aws_s3_bucket" "sandbox" {
  bucket = "${var.project_name}-sandbox-${var.environment}"
}
```

> **In one sentence:** Make one S3 bucket called `safety-lake-sandbox-local`.

Why:
- `resource "<TYPE>" "<NAME>"`: the type `aws_s3_bucket` is the kind of AWS thing; the name `sandbox` is
  **Terraform's own label** for it, used to refer to it in code (`aws_s3_bucket.sandbox`). AWS never sees that label.
- `"${...}"` is string interpolation: the bucket becomes `safety-lake-sandbox-local`.
- Why "sandbox" and not "raw": the real raw bucket needs **Object Lock**, which can only be switched on when a bucket
  is created. It gets its own bucket in step 5. This one is only for learning.

### `infra/outputs.tf`

```hcl
output "sandbox_bucket_name" {
  description = "Name of the learning bucket."
  value       = aws_s3_bucket.sandbox.bucket
}

output "sandbox_bucket_arn" {
  description = "ARN of the learning bucket."
  value       = aws_s3_bucket.sandbox.arn
}
```

> **In one sentence:** After creating the bucket, print its name and its unique AWS ID (ARN).

Why:
- References follow `<type>.<name>.<attribute>`. `.arn` is something **AWS** creates; you only learn it after apply.
- Outputs are how scripts (your generator, CI) read values from Terraform: `tflocal output -raw sandbox_bucket_name`.
- An **ARN** (Amazon Resource Name) is the unique ID of anything in AWS. IAM policies use ARNs to say
  "this role may touch *this* bucket". You will use them a lot from step 4.

---

## 1.2 `.gitignore` (project root, not in infra/)

If step 0 already created it, check it contains all of these:

```gitignore
# Terraform
.terraform/
*.tfstate
*.tfstate.*
localstack_providers_override.tf

# Python
.venv/
__pycache__/
.pytest_cache/
```

> **In one sentence:** A list of files git must ignore: downloads, secrets and temporary files.

Why:
- `.terraform/` is the downloaded provider (hundreds of MB), recreated by `init`.
- `*.tfstate` holds **everything Terraform knows**, including secrets in real projects. Teams store it remotely
  (S3 + locking), never in git.
- `localstack_providers_override.tf` is a temporary file `tflocal` writes while it runs (the LocalStack address).
- **Do commit** `.terraform.lock.hcl`: it pins the exact provider version (6.75.0) so everyone gets the same one.

---

## 1.3 Run it (inside `infra/`)

```bash
cd infra     # from the project root
```

> **In one sentence:** Go into the folder where the Terraform files are.

| # | Command | You should see |
|---|---|---|
| 1 | `tflocal init` | `Terraform has been successfully initialized!` |
| 2 | `tflocal fmt` | nothing, or the names of files it tidied |
| 3 | `tflocal validate` | `Success! The configuration is valid.` |
| 4 | `tflocal plan` | `+ resource "aws_s3_bucket" "sandbox"` … `Plan: 1 to add, 0 to change, 0 to destroy.` |
| 5 | `tflocal apply` then type `yes` | `Apply complete! Resources: 1 added` and the two outputs |
| 6 | `awsl s3 ls` | `… safety-lake-sandbox-local` |
| 7 | `awsl s3api get-bucket-tagging --bucket safety-lake-sandbox-local` | the 3 tags: project, environment, managed_by |
| 8 | `tflocal output` | `sandbox_bucket_arn = "arn:aws:s3:::safety-lake-sandbox-local"` and the name |
| 9 | `tflocal state list` | `aws_s3_bucket.sandbox` |
| 10 | `tflocal plan` | `No changes. Your infrastructure matches the configuration.` |
| 11 | `tflocal destroy` then `yes` | `Destroy complete! Resources: 1 destroyed.` |
| 12 | `tflocal apply` then `yes` | the bucket is back: everything is rebuildable from code |

Expected output of step 5 (end):

```
Apply complete! Resources: 1 added, 0 changed, 0 destroyed.

Outputs:

sandbox_bucket_arn = "arn:aws:s3:::safety-lake-sandbox-local"
sandbox_bucket_name = "safety-lake-sandbox-local"
```

Also open https://app.localstack.cloud → **Resource Browser → S3**: your bucket is there with its tags.

---

## 1.4 Break it on purpose (the best part)

Try each, read what Terraform says, write your answer in `guide/notes.md`, then open the answer.

**A. Change a name.** In `variables.tf` set `environment` default to `"dev"`, then `tflocal plan`.
Why does it say `-/+ … must be replaced` instead of "update"? (Set it back to `"local"` after.)

<details><summary>Answer</summary>

A bucket name can never change in AWS. Terraform knows that, so the only way to get the new name is to
**delete the old bucket and create a new one**. That is what `-/+` (replace) means. In real life a replace on a bucket
full of data is dangerous: always read the plan for `-/+` before typing `yes`.
</details>

**B. Delete it behind Terraform's back.** `awsl s3 rb s3://safety-lake-sandbox-local`, then `tflocal plan`.
What does Terraform want, and how did it know?

<details><summary>Answer</summary>

`plan` first **refreshes**: it asks AWS whether everything in the state file still exists. The bucket is gone, so it
plans to create it again (`1 to add`). This is called **drift** (reality no longer matches code). Run `tflocal apply`
to fix it.
</details>

**C. Restart LocalStack.** `(cd ../../emulator && docker compose restart)` from `infra/`, wait ~20 s,
then run `tflocal plan`. Why does the state file still list the bucket, but the plan wants to create it again?

<details><summary>Answer</summary>

Your LocalStack plan has **no persistence**: a restart wipes every bucket, queue and table. The state file on your disk
still remembers the bucket, but on refresh AWS (LocalStack) says it does not exist, so it is the same drift as B.
Lesson: on LocalStack, after any restart, run `tflocal apply` to rebuild everything. Real AWS never forgets.
</details>

---

## 1.5 Commit

```bash
cd ..               # back to the project root
git status          # must NOT show terraform.tfstate, .terraform/ or localstack_providers_override.tf
git add .gitignore infra/*.tf infra/.terraform.lock.hcl
git commit -m "step 1: first terraform bucket"
```

> **In one sentence:** Check that no secret files are included, then save your work in git.

---

## 1.6 Write in `guide/notes.md`

1. What does `terraform.tfstate` store, and why is it never committed?
2. Why is `.terraform.lock.hcl` committed?
3. Your answers to A, B and C, in your own words.
4. Anything that surprised you or broke.

**Done when:** the 12 commands gave the expected results, `notes.md` has your answers, and the commit exists.
Then say **"review step 1"**.

---

## If something goes wrong

| Error | Fix |
|---|---|
| `tflocal: command not found` | `bash guide/prereqs.sh`, then `source ~/.bashrc` |
| `connection refused … localhost:4566` | LocalStack is down: from the project root `(cd ../emulator && docker compose up -d)` |
| `Error: Invalid reference` | a typo in `var.` or `aws_s3_bucket.sandbox`: compare with the code above |
| `BucketAlreadyOwnedByYou` on apply | the bucket exists but is not in state (drift): `awsl s3 rb s3://safety-lake-sandbox-local`, then apply |
| `Unsupported Terraform Core version` | `terraform version` must be 1.10 or newer |
