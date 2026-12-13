#Requires -Version 7.0
[CmdletBinding()]
param([switch]$SelfTest,[string]$PythonExecutable)
$ErrorActionPreference='Stop'
if(-not $IsWindows){ throw 'Build-Windows.ps1 需要 Windows。' }
if($PythonExecutable){
  $resolved=(Resolve-Path -LiteralPath $PythonExecutable).Path
  $env:QIYU_PYTHON=$resolved
}
$Garden=$PSScriptRoot
$project=Join-Path $Garden 'QiYu_V1'
$source=Join-Path $project 'src'
$state=Join-Path $project 'shared-v7'
$null=New-Item -ItemType Directory -Path $state -Force
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User
$system=[Security.Principal.SecurityIdentifier]::new('S-1-5-18')
$dir=[IO.DirectoryInfo]::new($state); $acl=[IO.FileSystemAclExtensions]::GetAccessControl($dir,[Security.AccessControl.AccessControlSections]::Access)
$acl.SetAccessRuleProtection($true,$false)
foreach($id in @($sid,$system)){
 $rule=[Security.AccessControl.FileSystemAccessRule]::new($id,'FullControl','ContainerInherit,ObjectInherit','None','Allow')
 $acl.SetAccessRule($rule)
}
[IO.FileSystemAclExtensions]::SetAccessControl($dir,$acl)
$cert=Join-Path $state 'identity-cert.pem';$key=Join-Path $state 'identity-key.pem'
if ((Test-Path -LiteralPath $cert) -xor (Test-Path -LiteralPath $key)) {throw '共享证书不完整；保留现有状态以防已绑定设备失效。'}
if (!(Test-Path -LiteralPath $cert)) {
 $rsa=[Security.Cryptography.RSA]::Create(3072)
 try{
   $req=[Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=QiYu Shared Space',$rsa,
      [Security.Cryptography.HashAlgorithmName]::SHA256,[Security.Cryptography.RSASignaturePadding]::Pkcs1)
   $ext=[Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new([Security.Cryptography.X509Certificates.X509KeyUsageFlags]::DigitalSignature,$true)
   $null=$req.CertificateExtensions.Add($ext)
   $issued=$req.CreateSelfSigned([DateTimeOffset]::UtcNow.AddMinutes(-20),[DateTimeOffset]::UtcNow.AddYears(4))
   try{
     [IO.File]::WriteAllText($key,$rsa.ExportPkcs8PrivateKeyPem())
     [IO.File]::WriteAllText($cert,$issued.ExportCertificatePem())
   }finally{$issued.Dispose()}
 }finally{$rsa.Dispose()}
}

$csc=Join-Path ([Environment]::GetFolderPath('Windows')) 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if(!(Test-Path -LiteralPath $csc)){throw '需要 .NET Framework 4.x 的 C# 编译器。'}
function Build([string]$name,[string]$file){
 $dest=Join-Path $Garden $name
 $code=Join-Path $source $file
 & $csc /nologo /target:winexe /codepage:65001 "/out:$dest" /r:System.Web.Extensions.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll $code
 if($LASTEXITCODE -ne 0){throw ('构建失败: '+$file)}
}
Build '栖语模型配置.exe' 'ModelSettingsWindow.cs'
Build '栖语桌面版.exe' 'NativeDesktop.cs'
Build '栖语共享版.exe' 'NativeSharedDesktop.cs'
if($SelfTest){
 $proof=Join-Path $project 'shared-test-verified.txt'
 $app=Join-Path $Garden '栖语共享版.exe'
 $job=Start-Process -FilePath $app -ArgumentList ('--self-test "'+$proof+'"') -WindowStyle Hidden -Wait -PassThru
 if($job.ExitCode -ne 0){throw "共享版自测失败：$proof"}
 Get-Content -LiteralPath $proof
}
